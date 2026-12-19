//go:build windows

package main

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"time"
	"unsafe"
)

var (
	user32   = syscall.NewLazyDLL("user32.dll")
	kernel32 = syscall.NewLazyDLL("kernel32.dll")
	shcore   = syscall.NewLazyDLL("shcore.dll")

	pEnumDisplayMonitors  = user32.NewProc("EnumDisplayMonitors")
	pGetMonitorInfo       = user32.NewProc("GetMonitorInfoW")
	pEnumWindows          = user32.NewProc("EnumWindows")
	pGetWindowText        = user32.NewProc("GetWindowTextW")
	pGetClassName         = user32.NewProc("GetClassNameW")
	pIsWindow             = user32.NewProc("IsWindow")
	pIsWindowVisible      = user32.NewProc("IsWindowVisible")
	pIsIconic             = user32.NewProc("IsIconic")
	pIsZoomed             = user32.NewProc("IsZoomed")
	pGetWindowRect        = user32.NewProc("GetWindowRect")
	pSetWindowPos         = user32.NewProc("SetWindowPos")
	pShowWindow           = user32.NewProc("ShowWindow")
	pGetWindowLongPtr     = user32.NewProc("GetWindowLongPtrW")
	pSetWindowLongPtr     = user32.NewProc("SetWindowLongPtrW")
	pPostMessage          = user32.NewProc("PostMessageW")
	pSetForegroundWindow  = user32.NewProc("SetForegroundWindow")
	pBringWindowToTop     = user32.NewProc("BringWindowToTop")
	pGetForegroundWindow  = user32.NewProc("GetForegroundWindow")
	pGetWindowThreadPID   = user32.NewProc("GetWindowThreadProcessId")
	pAttachThreadInput    = user32.NewProc("AttachThreadInput")
	pSetDPIContext        = user32.NewProc("SetProcessDpiAwarenessContext")
	pSetDPIAware          = user32.NewProc("SetProcessDPIAware")
	pGetCurrentThreadID   = kernel32.NewProc("GetCurrentThreadId")
	pGetDpiForMonitor     = shcore.NewProc("GetDpiForMonitor")
	pGetDisplayBufferSize = user32.NewProc("GetDisplayConfigBufferSizes")
	pQueryDisplayConfig   = user32.NewProc("QueryDisplayConfig")
)

type rect struct{ Left, Top, Right, Bottom int32 }

type monitorInfoEx struct {
	Size          uint32
	Monitor, Work rect
	Flags         uint32
	Device        [32]uint16
}

const (
	swHide           = 0
	swShowNormal     = 1
	swShowNoActivate = 4
	swRestore        = 9
	swpNoActivate    = 0x0010
	swpFrameChanged  = 0x0020
	swpShowWindow    = 0x0040
	wsOverlapped     = 0x00CF0000 // WS_OVERLAPPEDWINDOW
	wsPopup          = 0x80000000
	wmClose          = 0x0010
)

var (
	hwndTopmost   = ^uintptr(0)
	hwndNoTopmost = ^uintptr(1)
	styleIndex    = ^uintptr(15) // GWL_STYLE = -16
)

// ---------- Monitores ----------
var (
	monitorLock  sync.Mutex
	monitorFound []monitor
	monitorBack  = syscall.NewCallback(func(handle, dc, bounds, data uintptr) uintptr {
		var info monitorInfoEx
		info.Size = uint32(unsafe.Sizeof(info))
		if ok, _, _ := pGetMonitorInfo.Call(handle, uintptr(unsafe.Pointer(&info))); ok == 0 {
			return 1
		}
		var dpiX, dpiY uint32
		scale := 100
		if pGetDpiForMonitor.Find() == nil {
			if hr, _, _ := pGetDpiForMonitor.Call(handle, 0, uintptr(unsafe.Pointer(&dpiX)), uintptr(unsafe.Pointer(&dpiY))); hr == 0 && dpiX > 0 {
				scale = int(dpiX) * 100 / 96
			}
		}
		w, h := info.Monitor.Right-info.Monitor.Left, info.Monitor.Bottom-info.Monitor.Top
		monitorFound = append(monitorFound, monitor{
			ID: syscall.UTF16ToString(info.Device[:]), X: info.Monitor.Left, Y: info.Monitor.Top, W: w, H: h,
			Primary: info.Flags&1 != 0, Scale: scale, Orientation: orientation(w, h),
		})
		return 1
	})
)

func listMonitors() []monitor {
	var found []monitor
	// Diagnóstico: ADK_FAKE_MONITORS aponta para um JSON com a lista de monitores, relido a cada consulta,
	// para simular a conexão e a desconexão de um projetor sem o equipamento.
	if file := os.Getenv("ADK_FAKE_MONITORS"); file != "" {
		if data, err := os.ReadFile(file); err == nil && json.Unmarshal(data, &found) == nil && len(found) > 0 {
			return labelled(found)
		}
	}
	monitorLock.Lock()
	monitorFound = nil
	pEnumDisplayMonitors.Call(0, 0, monitorBack, 0)
	found = monitorFound
	monitorLock.Unlock()
	return labelled(found)
}

func labelled(found []monitor) []monitor {
	ordered := orderMonitors(found)
	for i := range ordered {
		name := fmt.Sprintf("Tela %d", i+1)
		if ordered[i].Primary {
			name += " (principal)"
		}
		ordered[i].Label = fmt.Sprintf("%s · %d×%d · %d%%", name, ordered[i].W, ordered[i].H, ordered[i].Scale)
	}
	return ordered
}

// Modo de projeção atual do Windows (Win + P): clone = Duplicar, extend = Estender.
func displayTopology() string {
	var paths, modes uint32
	const databaseCurrent = 4
	if pGetDisplayBufferSize.Find() != nil || pQueryDisplayConfig.Find() != nil {
		return ""
	}
	if r, _, _ := pGetDisplayBufferSize.Call(databaseCurrent, uintptr(unsafe.Pointer(&paths)), uintptr(unsafe.Pointer(&modes))); r != 0 {
		return ""
	}
	pathBuf, modeBuf := make([]byte, int(paths)*72+8), make([]byte, int(modes)*64+8)
	var topology uint32
	if r, _, _ := pQueryDisplayConfig.Call(databaseCurrent, uintptr(unsafe.Pointer(&paths)), uintptr(unsafe.Pointer(&pathBuf[0])),
		uintptr(unsafe.Pointer(&modes)), uintptr(unsafe.Pointer(&modeBuf[0])), uintptr(unsafe.Pointer(&topology))); r != 0 {
		return ""
	}
	return map[uint32]string{1: "internal", 2: "clone", 4: "extend", 8: "external"}[topology]
}

// ---------- Janelas ----------
var (
	windowLock sync.Mutex
	windowFn   func(hwnd uintptr) bool
	windowBack = syscall.NewCallback(func(hwnd, data uintptr) uintptr {
		if windowFn(hwnd) {
			return 1
		}
		return 0
	})
)

func eachWindow(fn func(hwnd uintptr) bool) {
	windowLock.Lock()
	windowFn = fn
	pEnumWindows.Call(windowBack, 0)
	windowFn = nil
	windowLock.Unlock()
}

func windowTitle(hwnd uintptr) string {
	var title [256]uint16
	pGetWindowText.Call(hwnd, uintptr(unsafe.Pointer(&title[0])), uintptr(len(title)))
	return syscall.UTF16ToString(title[:])
}

func isChromeWindow(hwnd uintptr) bool {
	var class [64]uint16
	pGetClassName.Call(hwnd, uintptr(unsafe.Pointer(&class[0])), uintptr(len(class)))
	return syscall.UTF16ToString(class[:]) == "Chrome_WidgetWin_1"
}

// Janelas do Chrome cujo título atende ao teste. Só o título único desta execução identifica a projeção.
func chromeWindows(match func(title string) bool) []uintptr {
	var out []uintptr
	eachWindow(func(hwnd uintptr) bool {
		if isChromeWindow(hwnd) && match(windowTitle(hwnd)) {
			out = append(out, hwnd)
		}
		return true
	})
	return out
}

func alive(hwnd uintptr) bool {
	ok, _, _ := pIsWindow.Call(hwnd)
	return hwnd != 0 && ok != 0
}
func test(proc *syscall.LazyProc, hwnd uintptr) bool { ok, _, _ := proc.Call(hwnd); return ok != 0 }

func windowRect(hwnd uintptr) rect {
	var r rect
	pGetWindowRect.Call(hwnd, uintptr(unsafe.Pointer(&r)))
	return r
}

func monitorRect(m monitor) rect { return rect{m.X, m.Y, m.X + m.W, m.Y + m.H} }

// Sem borda, sobre o monitor inteiro (a barra de tarefas fica por baixo) e sem tirar o foco do painel.
func placeWindow(hwnd uintptr, r rect, borderless bool) {
	style, _, _ := pGetWindowLongPtr.Call(hwnd, styleIndex)
	if borderless {
		style = (style &^ wsOverlapped) | wsPopup
	} else {
		style = (style &^ wsPopup) | wsOverlapped
	}
	pSetWindowLongPtr.Call(hwnd, styleIndex, style)
	if test(pIsZoomed, hwnd) {
		pShowWindow.Call(hwnd, swShowNormal)
	} else if test(pIsIconic, hwnd) || !test(pIsWindowVisible, hwnd) {
		pShowWindow.Call(hwnd, swShowNoActivate)
	}
	order := hwndNoTopmost
	if borderless {
		order = hwndTopmost
	}
	pSetWindowPos.Call(hwnd, order, uintptr(r.Left), uintptr(r.Top), uintptr(r.Right-r.Left), uintptr(r.Bottom-r.Top),
		swpNoActivate|swpFrameChanged|swpShowWindow)
}

func closeWindow(hwnd uintptr) { pPostMessage.Call(hwnd, wmClose, 0, 0) }

// O Windows só deixa trazer à frente quem compartilha a fila de entrada da janela ativa.
func focusWindow(hwnd uintptr) {
	if !alive(hwnd) {
		return
	}
	foreground, _, _ := pGetForegroundWindow.Call()
	var other, me uintptr
	if foreground != 0 {
		other, _, _ = pGetWindowThreadPID.Call(foreground, 0)
	}
	me, _, _ = pGetCurrentThreadID.Call()
	attached := other != 0 && other != me
	if attached {
		pAttachThreadInput.Call(me, other, 1)
	}
	if test(pIsIconic, hwnd) {
		pShowWindow.Call(hwnd, swRestore)
	}
	pBringWindowToTop.Call(hwnd)
	pSetForegroundWindow.Call(hwnd)
	if attached {
		pAttachThreadInput.Call(me, other, 0)
	}
}

// ---------- Chrome ----------
// Caminho do Google Chrome: Registro do Windows (instalação por usuário ou para todos) e pastas padrão.
// Sem Chrome devolve vazio e o chamador usa o navegador padrão do sistema.
func findChrome() string {
	exists := func(path string) bool {
		info, err := os.Stat(path)
		return err == nil && !info.IsDir()
	}
	for _, key := range []string{
		`HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe`,
		`HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe`,
		`HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe`,
	} {
		out, err := exec.Command("reg", "query", key, "/ve").Output()
		if err != nil {
			continue
		}
		for _, line := range strings.Split(string(out), "\n") {
			if i := strings.Index(line, "REG_SZ"); i >= 0 {
				if path := strings.Trim(strings.TrimSpace(line[i+len("REG_SZ"):]), `"`); exists(path) {
					return path
				}
			}
		}
	}
	for _, env := range []string{"ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA", "ProgramW6432"} {
		if root := os.Getenv(env); root != "" {
			if path := filepath.Join(root, "Google", "Chrome", "Application", "chrome.exe"); exists(path) {
				return path
			}
		}
	}
	return ""
}

// ---------- Controle das duas janelas ----------
type controller struct {
	mu      sync.Mutex
	cfg     displayConfig
	path    string
	chrome  string
	url     string
	session string

	proj, panel  uintptr
	launchedProj time.Time
	panelBefore  map[uintptr]bool
	panelFrom    time.Time
	panelPlaced  bool
	focusDone    bool
	expectProj   bool // a projeção deve aparecer no monitor secundário e ainda não foi vista
	hidden       bool
	hadTarget    bool
	manualWindow bool // aberta por "Ver projeção" com um monitor só: janela comum, sem tela cheia forçada
	known        string
	refocus      time.Time // até quando o foco volta ao painel se o Chrome ativar a projeção
}

func (c *controller) title() string { return "AD Kasper • " + c.session }

func isPanelTitle(title string) bool {
	return strings.Contains(title, "AD Kasper") && strings.Contains(title, "Mesa de proje")
}

func (c *controller) projectorURL() string {
	return entryURL(c.url, "projetor.html", "#desk="+c.session)
}

func (c *controller) panelURL() string { return entryURL(c.url, "", "#desk="+c.session) }

func (c *controller) launchProjector(target *monitor) {
	args := []string{"--app=" + c.projectorURL()}
	if target != nil {
		args = append(args, fmt.Sprintf("--window-position=%d,%d", target.X, target.Y), fmt.Sprintf("--window-size=%d,%d", target.W, target.H))
	} else {
		args = append(args, "--window-size=1280,720")
	}
	if err := exec.Command(c.chrome, args...).Start(); err != nil {
		log.Println("projeção:", err)
		return
	}
	c.launchedProj = time.Now()
}

func (c *controller) launchPanel(primary *monitor) {
	c.panelBefore = map[uintptr]bool{}
	for _, hwnd := range chromeWindows(isPanelTitle) {
		c.panelBefore[hwnd] = true
	}
	args := []string{"--new-window"}
	if primary != nil {
		args = append(args, fmt.Sprintf("--window-position=%d,%d", primary.X, primary.Y))
	}
	if err := exec.Command(c.chrome, append(args, c.panelURL())...).Start(); err != nil {
		log.Println("painel:", err)
	}
	c.panelFrom = time.Now()
}

func (c *controller) findProjector() uintptr {
	if alive(c.proj) {
		return c.proj
	}
	c.proj = 0
	if found := chromeWindows(func(t string) bool { return strings.Contains(t, c.title()) }); len(found) > 0 {
		c.proj = found[0]
	}
	return c.proj
}

func (c *controller) findPanel() uintptr {
	if alive(c.panel) {
		return c.panel
	}
	c.panel = 0
	if c.panelFrom.IsZero() {
		return 0
	}
	for _, hwnd := range chromeWindows(isPanelTitle) {
		if !c.panelBefore[hwnd] {
			c.panel = hwnd
			c.panelPlaced = false
			break
		}
	}
	return c.panel
}

// Garante o painel no monitor principal, mesmo que o Chrome tenha lembrado outra posição.
func (c *controller) placePanel(list []monitor) {
	primary, ok := primaryOf(list)
	if !ok || c.panelPlaced {
		return
	}
	c.panelPlaced = true
	r := windowRect(c.panel)
	cx, cy := (r.Left+r.Right)/2, (r.Top+r.Bottom)/2
	if cx >= primary.X && cx < primary.X+primary.W && cy >= primary.Y && cy < primary.Y+primary.H {
		return
	}
	pShowWindow.Call(c.panel, swRestore)
	pSetWindowPos.Call(c.panel, hwndNoTopmost, uintptr(primary.X+40), uintptr(primary.Y+40), uintptr(primary.W*8/10), uintptr(primary.H*8/10), swpNoActivate)
	pShowWindow.Call(c.panel, 3) // SW_MAXIMIZE
}

func signature(list []monitor) string {
	var b strings.Builder
	for _, m := range list {
		fmt.Fprintf(&b, "%s:%d,%d,%d,%d;", m.ID, m.X, m.Y, m.W, m.H)
	}
	return b.String()
}

func (c *controller) tick() {
	c.mu.Lock()
	defer c.mu.Unlock()
	list := listMonitors()
	target, hasTarget := chooseTarget(list, c.cfg.Monitor)
	changed := signature(list) != c.known
	c.known = signature(list)
	panel := c.findPanel()
	if panel != 0 {
		c.placePanel(list)
	}
	hwnd := c.findProjector()

	if hwnd == 0 {
		launching := time.Since(c.launchedProj) < 25*time.Second
		wantOpen := hasTarget && c.cfg.AutoOpen && (c.expectProj || (changed && !c.hadTarget))
		if wantOpen && !launching && c.chrome != "" {
			c.launchProjector(&target)
			c.expectProj = false
		}
	} else if c.manualWindow {
		// Janela aberta à mão num monitor só: não é forçada. Ao chegar um segundo monitor, vai para ele.
		if hasTarget && changed && !c.hadTarget && c.cfg.AutoOpen {
			c.manualWindow = false
		}
	} else if !hasTarget {
		// Monitor desconectado: a projeção nunca pode cobrir o painel.
		if !c.hidden {
			pShowWindow.Call(hwnd, swHide)
			c.hidden = true
		}
	} else {
		if c.hidden && !c.cfg.Reconnect {
			c.hadTarget = hasTarget
			return
		}
		want := monitorRect(target)
		if !c.cfg.Fullscreen {
			want = rect{target.X + target.W/10, target.Y + target.H/10, target.X + target.W*9/10, target.Y + target.H*9/10}
		}
		if c.hidden || windowRect(hwnd) != want || !test(pIsWindowVisible, hwnd) {
			placeWindow(hwnd, want, c.cfg.Fullscreen)
			c.hidden = false
			c.refocus = time.Now().Add(8 * time.Second)
			if panel != 0 && (!c.focusDone || changed) {
				c.focusDone = true
				focusWindow(panel)
			}
		}
	}
	if !hasTarget && !c.expectProj && !c.focusDone && panel != 0 && c.panelPlaced {
		c.focusDone = true
		focusWindow(panel)
	}
	// O Chrome ativa a janela nova um pouco depois de aparecer: o teclado e o mouse ficam com o painel.
	if panel != 0 && hwnd != 0 && time.Now().Before(c.refocus) {
		if foreground, _, _ := pGetForegroundWindow.Call(); foreground == hwnd {
			focusWindow(panel)
		}
	}
	c.hadTarget = hasTarget
}

func (c *controller) loop() {
	for range time.Tick(600 * time.Millisecond) {
		c.tick()
	}
}

// ---------- displayBackend ----------
func (c *controller) state() displayState {
	c.mu.Lock()
	defer c.mu.Unlock()
	list := listMonitors()
	target, ok := chooseTarget(list, c.cfg.Monitor)
	state := displayState{Available: true, Config: c.cfg, Monitors: list, Topology: displayTopology(), Open: alive(c.proj)}
	if ok {
		state.Target = target.ID
	}
	return state
}

func (c *controller) update(cfg displayConfig) displayState {
	c.mu.Lock()
	list := listMonitors()
	if cfg.Monitor != "" {
		if m, ok := chooseTarget(list, cfg.Monitor); !ok || !strings.EqualFold(m.ID, cfg.Monitor) {
			cfg.Monitor = c.cfg.Monitor
		}
	}
	moved := cfg.Monitor != c.cfg.Monitor || cfg.Fullscreen != c.cfg.Fullscreen
	c.cfg = cfg
	saveDisplayConfig(c.path, cfg)
	if moved && alive(c.proj) {
		c.hidden = false
		c.manualWindow = false
		c.known = "" // força o reposicionamento no próximo ciclo
	}
	if cfg.AutoOpen && !alive(c.proj) {
		c.expectProj = true
	}
	c.mu.Unlock()
	c.tick()
	return c.state()
}

func (c *controller) identify() {
	list := listMonitors()
	panel := func() uintptr { c.mu.Lock(); defer c.mu.Unlock(); return c.panel }
	for i, m := range list {
		title := fmt.Sprintf("AD Kasper identificar %d", i+1)
		args := []string{"--app=" + c.url + fmt.Sprintf("identificar.html?n=%d", i+1),
			fmt.Sprintf("--window-position=%d,%d", m.X+m.W/2-240, m.Y+m.H/2-150), "--window-size=480,300"}
		if exec.Command(c.chrome, args...).Start() != nil {
			continue
		}
		go func(m monitor, title string) {
			deadline := time.Now().Add(12 * time.Second)
			for time.Now().Before(deadline) {
				if found := chromeWindows(func(t string) bool { return strings.Contains(t, title) }); len(found) > 0 {
					hwnd := found[0]
					placeWindow(hwnd, rect{m.X + m.W/2 - 240, m.Y + m.H/2 - 150, m.X + m.W/2 + 240, m.Y + m.H/2 + 150}, true)
					time.Sleep(3 * time.Second)
					closeWindow(hwnd)
					time.Sleep(500 * time.Millisecond)
					focusWindow(panel())
					return
				}
				time.Sleep(200 * time.Millisecond)
			}
		}(m, title)
	}
}

// Abre a projeção sob pedido: no monitor secundário em tela cheia, ou numa janela comum quando só há um monitor.
func (c *controller) openProjection() (string, error) {
	if c.chrome == "" {
		return "", errors.New("Google Chrome não encontrado")
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	list := listMonitors()
	target, ok := chooseTarget(list, c.cfg.Monitor)
	if hwnd := c.findProjector(); hwnd != 0 {
		c.hidden = false
		c.known = ""
		if !ok {
			c.manualWindow = true
			placeWindow(hwnd, rect{80, 80, 1360, 800}, false)
			return "window", nil
		}
		c.manualWindow = false
		return "monitor", nil
	}
	if ok {
		c.manualWindow = false
		c.launchProjector(&target)
		return "monitor", nil
	}
	c.manualWindow = true
	c.launchProjector(nil)
	return "window", nil
}

func (c *controller) extend() error {
	return exec.Command(filepath.Join(os.Getenv("WINDIR"), "System32", "DisplaySwitch.exe"), "/extend").Start()
}

func openWindowsDesk(url string) error {
	// Coordenadas físicas em qualquer escala: cada monitor pode ter uma escala diferente.
	if pSetDPIContext.Find() == nil {
		pSetDPIContext.Call(^uintptr(3)) // DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
	} else {
		pSetDPIAware.Call()
	}
	chrome := findChrome()
	if chrome == "" {
		return openDefaultBrowser(entryURL(url, "", ""))
	}
	var secret [16]byte
	if _, err := rand.Read(secret[:]); err != nil {
		return err
	}
	c := &controller{chrome: chrome, url: url, session: hex.EncodeToString(secret[:]), path: configPath(port)}
	c.cfg = loadDisplayConfig(c.path)
	backend = c

	list := listMonitors()
	target, hasTarget := chooseTarget(list, c.cfg.Monitor)
	primary, hasPrimary := primaryOf(list)
	if hasTarget && c.cfg.AutoOpen {
		c.launchProjector(&target)
	}
	if hasPrimary {
		c.launchPanel(&primary)
	} else {
		c.launchPanel(nil)
	}
	c.hadTarget = hasTarget
	c.known = signature(list)
	go c.loop()
	return nil
}

func init() { openDesktop = openWindowsDesk }
