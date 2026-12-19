package main

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestChooseTarget(t *testing.T) {
	main := monitor{ID: "D1", X: 0, Y: 0, W: 1920, H: 1080, Primary: true}
	right := monitor{ID: "D2", X: 1920, Y: 0, W: 1280, H: 720}
	left := monitor{ID: "D3", X: -1920, Y: 0, W: 1920, H: 1080}
	above := monitor{ID: "D4", X: 0, Y: -1080, W: 1920, H: 1080}
	cases := []struct {
		name   string
		list   []monitor
		wanted string
		want   string
	}{
		{"um monitor", []monitor{main}, "", ""},
		{"direita", []monitor{main, right}, "", "D2"},
		{"esquerda com coordenadas negativas", []monitor{left, main}, "", "D3"},
		{"acima", []monitor{above, main}, "", "D4"},
		{"três, escolhido", []monitor{main, right, left}, "D2", "D2"},
		{"três, padrão é o mais à esquerda", []monitor{main, right, left}, "", "D3"},
		{"escolhido desconectado", []monitor{main, right}, "D9", "D2"},
		{"escolher o principal não vale", []monitor{main, right}, "D1", "D2"},
	}
	for _, c := range cases {
		got, ok := chooseTarget(c.list, c.wanted)
		if c.want == "" && ok {
			t.Errorf("%s: esperava nenhum, veio %s", c.name, got.ID)
		}
		if c.want != "" && got.ID != c.want {
			t.Errorf("%s: esperava %s, veio %q", c.name, c.want, got.ID)
		}
	}
}

func TestEntryURLSendsEveryWindowThroughTheUpdatePage(t *testing.T) {
	base := "http://127.0.0.1:17358/"
	cases := []struct{ page, hash, want string }{
		{"", "#desk=ab12", base + "atualizar#desk=ab12"},
		{"projetor.html", "#desk=ab12", base + "atualizar?p=projetor#desk=ab12"},
		{"", "", base + "atualizar"},
		{"index.html", "", base + "atualizar"}, // só a projeção tem destino próprio
	}
	for _, c := range cases {
		if got := entryURL(base, c.page, c.hash); got != c.want {
			t.Errorf("entryURL(%q, %q): %s, esperava %s", c.page, c.hash, got, c.want)
		}
	}
}

func TestUpdatePageOnlyTouchesTheAppCachesAndAlwaysContinues(t *testing.T) {
	rec := httptest.NewRecorder()
	updatePage(rec, httptest.NewRequest(http.MethodGet, "/atualizar", nil))
	body := rec.Body.String()
	if rec.Code != 200 || rec.Header().Get("Cache-Control") != "no-store" || !strings.HasPrefix(rec.Header().Get("Content-Type"), "text/html") {
		t.Fatalf("resposta inesperada: %d %v", rec.Code, rec.Header())
	}
	for _, must := range []string{
		"Mesa de projeção",      // o título que o gerenciador de telas procura no painel
		"ad-kasper-shell:",      // só os caches do aplicativo
		"getRegistration()",     // o registro do service worker desta origem
		"ad-kasper:ativar",      // a ativação pedida ao service worker novo
		"navigator.locks",       // painel e projeção abrem juntos
		"setTimeout(go, 10000)", // nunca trava a abertura
		"location.replace(target)",
		"projetor.html",
	} {
		if !strings.Contains(body, must) {
			t.Errorf("a página de atualização não contém %q", must)
		}
	}
	for _, never := range []string{"localStorage", "indexedDB", "Clear-Site-Data", "unregister"} {
		if strings.Contains(body, never) {
			t.Errorf("a página de atualização não pode usar %q", never)
		}
	}
}

func TestAppFilesAreAlwaysRevalidatedAndNeverAnswered304(t *testing.T) {
	var seen http.Header
	h := revalidate(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { seen = r.Header.Clone() }))
	rec := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodGet, "/sw.js", nil)
	req.Header.Set("If-Modified-Since", "Mon, 02 Jan 2040 15:04:05 GMT")
	req.Header.Set("If-None-Match", `"abc"`)
	h.ServeHTTP(rec, req)
	if got := rec.Header().Get("Cache-Control"); got != "no-cache" {
		t.Errorf("Cache-Control %q, esperava no-cache", got)
	}
	for _, name := range []string{"If-Modified-Since", "If-None-Match", "If-Range"} {
		if seen.Get(name) != "" {
			t.Errorf("o cabeçalho condicional %s chegou ao servidor de arquivos", name)
		}
	}
}
