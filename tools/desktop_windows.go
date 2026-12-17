//go:build windows

package main

import (
	"crypto/rand"
	"encoding/hex"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

var user32 = syscall.NewLazyDLL("user32.dll")

type rect struct{ Left, Top, Right, Bottom int32 }
type monitorInfo struct {
	Size          uint32
	Monitor, Work rect
	Flags         uint32
}

func secondMonitor() (rect, bool) {
	var screen rect
	callback := syscall.NewCallback(func(monitor, dc, bounds, data uintptr) uintptr {
		var info monitorInfo
		info.Size = uint32(unsafe.Sizeof(info))
		ok, _, _ := user32.NewProc("GetMonitorInfoW").Call(monitor, uintptr(unsafe.Pointer(&info)))
		if ok != 0 && info.Flags&1 == 0 {
			screen = info.Monitor
			return 0
		}
		return 1
	})
	user32.NewProc("EnumDisplayMonitors").Call(0, 0, callback, 0)
	return screen, screen.Right > screen.Left
}

// Altera apenas a janela de saída identificada pelo token desta execução.
func fitOutput(session string, screen rect) {
	getText := user32.NewProc("GetWindowTextW")
	className := user32.NewProc("GetClassNameW")
	var output uintptr
	match := syscall.NewCallback(func(hwnd, data uintptr) uintptr {
		var title [256]uint16
		getText.Call(hwnd, uintptr(unsafe.Pointer(&title[0])), uintptr(len(title)))
		if !strings.Contains(syscall.UTF16ToString(title[:]), "AD Kasper • "+session) {
			return 1
		}
		var class [64]uint16
		className.Call(hwnd, uintptr(unsafe.Pointer(&class[0])), uintptr(len(class)))
		if syscall.UTF16ToString(class[:]) != "Chrome_WidgetWin_1" {
			return 1
		}
		output = hwnd
		return 0
	})
	for deadline := time.Now().Add(25 * time.Second); time.Now().Before(deadline); {
		user32.NewProc("EnumWindows").Call(match, 0)
		if output != 0 {
			styleIndex := ^uintptr(15) // GWL_STYLE = -16
			style, _, _ := user32.NewProc("GetWindowLongPtrW").Call(output, styleIndex)
			const decorations = 0x00CF0000 // WS_OVERLAPPEDWINDOW
			user32.NewProc("ShowWindow").Call(output, 9)
			user32.NewProc("SetWindowLongPtrW").Call(output, styleIndex, (style&^decorations)|0x80000000)
			user32.NewProc("SetWindowPos").Call(output, ^uintptr(0), uintptr(screen.Left), uintptr(screen.Top),
				uintptr(screen.Right-screen.Left), uintptr(screen.Bottom-screen.Top), 0x0030)
			return
		}
		time.Sleep(200 * time.Millisecond)
	}
	fmt.Println("Saída aberta. Se necessário, use o botão de tela cheia na janela do projetor.")
}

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

func openWindowsDesk(url string) error {
	// Coordenadas físicas, inclusive quando o projetor e o notebook usam escalas diferentes.
	user32.NewProc("SetProcessDPIAware").Call()
	browser := findChrome()
	if browser == "" {
		return openDefaultBrowser(url)
	}
	var secret [16]byte
	if _, err := rand.Read(secret[:]); err != nil {
		return err
	}
	session := hex.EncodeToString(secret[:])
	fragment := "#desk=" + session
	screen, extended := secondMonitor()
	if err := exec.Command(browser, "--app="+url+"projetor.html"+fragment).Start(); err != nil {
		return openDefaultBrowser(url)
	}
	if extended {
		go fitOutput(session, screen)
	}
	return exec.Command(browser, "--new-window", url+fragment).Start()
}

func init() { openDesktop = openWindowsDesk }
