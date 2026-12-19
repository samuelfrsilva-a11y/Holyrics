// Escolha do monitor de projeção e ponte HTTP com o painel (portável: não usa Win32).
package main

import (
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strings"
)

type monitor struct {
	ID          string `json:"id"`
	Label       string `json:"label"`
	X           int32  `json:"x"`
	Y           int32  `json:"y"`
	W           int32  `json:"w"`
	H           int32  `json:"h"`
	Primary     bool   `json:"primary"`
	Scale       int    `json:"scale"`
	Orientation string `json:"orientation"`
}

type displayConfig struct {
	Monitor    string `json:"monitor"`
	AutoOpen   bool   `json:"autoOpen"`
	Fullscreen bool   `json:"fullscreen"`
	Reconnect  bool   `json:"reconnect"`
}

type displayState struct {
	Available bool          `json:"available"`
	Config    displayConfig `json:"config"`
	Monitors  []monitor     `json:"monitors"`
	// extend, clone, internal, external ou vazio quando o Windows não informa.
	Topology string `json:"topology"`
	Target   string `json:"target"`
	Open     bool   `json:"open"`
}

type displayBackend interface {
	state() displayState
	update(displayConfig) displayState
	identify()
	openProjection() (string, error)
	extend() error
}

var backend displayBackend

// Endereço pelo qual o iniciador abre uma janela do AD Kasper: base termina em "/", page é "" (painel) ou
// "projetor.html" e hash é o "#desk=..." do gerenciador de telas. A página /atualizar confere o cache do navegador e segue.
func entryURL(base, page, hash string) string {
	query := ""
	if page == "projetor.html" {
		query = "?p=projetor"
	}
	return base + "atualizar" + query + hash
}

func defaultDisplayConfig() displayConfig {
	return displayConfig{AutoOpen: true, Fullscreen: true, Reconnect: true}
}

// Principal primeiro; os demais da esquerda para a direita e de cima para baixo (também com coordenadas negativas).
func orderMonitors(list []monitor) []monitor {
	out := append([]monitor(nil), list...)
	sort.SliceStable(out, func(i, j int) bool {
		a, b := out[i], out[j]
		if a.Primary != b.Primary {
			return a.Primary
		}
		if a.X != b.X {
			return a.X < b.X
		}
		return a.Y < b.Y
	})
	return out
}

// O escolhido vale se ainda estiver conectado e não for o principal; senão, o primeiro monitor secundário.
func chooseTarget(list []monitor, wanted string) (monitor, bool) {
	ordered := orderMonitors(list)
	var first *monitor
	for i := range ordered {
		m := ordered[i]
		if m.Primary {
			continue
		}
		if first == nil {
			first = &ordered[i]
		}
		if wanted != "" && strings.EqualFold(m.ID, wanted) {
			return m, true
		}
	}
	if first != nil {
		return *first, true
	}
	return monitor{}, false
}

func primaryOf(list []monitor) (monitor, bool) {
	for _, m := range list {
		if m.Primary {
			return m, true
		}
	}
	if len(list) > 0 {
		return list[0], true
	}
	return monitor{}, false
}

func orientation(w, h int32) string {
	if h > w {
		return "retrato"
	}
	return "paisagem"
}

func configPath(port string) string {
	dir, err := os.UserConfigDir()
	if err != nil || dir == "" {
		dir = os.TempDir()
	}
	return filepath.Join(dir, "AD-Kasper", "tela-"+port+".json")
}

func loadDisplayConfig(path string) displayConfig {
	cfg := defaultDisplayConfig()
	if data, err := os.ReadFile(path); err == nil {
		_ = json.Unmarshal(data, &cfg)
	}
	return cfg
}

func saveDisplayConfig(path string, cfg displayConfig) {
	if os.MkdirAll(filepath.Dir(path), 0o755) == nil {
		if data, err := json.Marshal(cfg); err == nil {
			_ = os.WriteFile(path, data, 0o644)
		}
	}
}

func sameOrigin(r *http.Request, host string) bool {
	origin := r.Header.Get("Origin")
	return origin == "" || origin == "http://"+host || origin == "http://localhost:"+strings.Split(host, ":")[1]
}

// API local usada só pela tela de configurações do painel.
func displayAPI(host string) http.Handler {
	reply := func(w http.ResponseWriter, value any) {
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		w.Header().Set("Cache-Control", "no-store")
		_ = json.NewEncoder(w).Encode(value)
	}
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if backend == nil {
			reply(w, displayState{Available: false})
			return
		}
		if r.Method != http.MethodGet && !sameOrigin(r, host) {
			http.Error(w, "origem recusada", http.StatusForbidden)
			return
		}
		switch {
		case r.URL.Path == "/api/display" && r.Method == http.MethodGet:
			reply(w, backend.state())
		case r.URL.Path == "/api/display" && r.Method == http.MethodPost:
			cfg := backend.state().Config
			if err := json.NewDecoder(http.MaxBytesReader(w, r.Body, 4096)).Decode(&cfg); err != nil {
				http.Error(w, "pedido inválido", http.StatusBadRequest)
				return
			}
			reply(w, backend.update(cfg))
		case r.URL.Path == "/api/display/identify" && r.Method == http.MethodPost:
			backend.identify()
			reply(w, map[string]bool{"ok": true})
		case r.URL.Path == "/api/display/open" && r.Method == http.MethodPost:
			mode, err := backend.openProjection()
			if err != nil {
				reply(w, map[string]any{"ok": false, "error": err.Error()})
				return
			}
			reply(w, map[string]any{"ok": true, "mode": mode})
		case r.URL.Path == "/api/display/extend" && r.Method == http.MethodPost:
			if err := backend.extend(); err != nil {
				reply(w, map[string]any{"ok": false, "error": err.Error()})
				return
			}
			reply(w, map[string]bool{"ok": true})
		default:
			http.NotFound(w, r)
		}
	})
}
