// Inicializador local do AD Kasper. Usa apenas a biblioteca padrão do Go.
package main

import (
	"flag"
	"fmt"
	"log"
	"mime"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"time"
)

var port = "17358"

func openDefaultBrowser(url string) error {
	return exec.Command("rundll32", "url.dll,FileProtocolHandler", url).Start()
}

// No Windows, o gerenciador de telas (desktop_windows.go) assume a abertura das duas janelas.
var openDesktop = func(base string) error { return openDefaultBrowser(entryURL(base, "", "")) }

// Todas as janelas do AD Kasper abertas pelo iniciador (painel e projeção) entram por /atualizar. O service worker
// de uma versão antiga atende "/" e "/projetor.html" com o cache dele antes de qualquer código novo rodar, e uma versão
// nova só o substitui quando todas as páginas antigas se fecham: com o Chrome fechado por inteiro isso nunca acontece.
// /atualizar não está no mapa de nenhum service worker do aplicativo, então a página chega sempre pela rede. Ela só
// age se o service worker registrado no navegador for de outra versão (revisão do cache em /sw.js): pede a atualização
// do registro, espera o worker novo instalar (ele confere o hash de todos os arquivos) e o ativa na hora pelo caminho
// normal do navegador (o worker novo aceita a mensagem "ad-kasper:ativar"; o que ele ativa apaga sozinho os caches
// antigos). Não se cancela o registro: o Chrome só o remove de fato quando nenhuma página o usa, e um register()
// nesse intervalo devolve um registro "fantasma" que some levando o worker novo junto. Nunca toca em favoritos,
// roteiros, localStorage, IndexedDB nem em dados de outros sites. Um Web Lock serializa o painel e a projeção, que
// abrem juntos. Se algo falhar ou demorar, a página segue em 10 s e o aplicativo abre do mesmo jeito.
const updateHTML = `<!doctype html>
<html lang="pt-BR"><meta charset="utf-8">
<title>AD Kasper · Mesa de projeção</title>
<body style="margin:0;background:#101a33;color:#fff;font:600 16px 'Segoe UI',Arial,sans-serif;display:grid;place-items:center;height:100vh;overflow:hidden;cursor:none">
<div>Abrindo o AD Kasper…</div>
<script>
(function () {
  var projector = new URLSearchParams(location.search).get('p') === 'projetor';
  var target = '/' + (projector ? 'projetor.html' : '') + location.hash;
  if (projector) document.title = 'AD Kasper • ' + ((/desk=([0-9a-f]+)/.exec(location.hash) || [])[1] || '');
  var finished = false;
  function go() { if (!finished) { finished = true; location.replace(target); } }
  setTimeout(go, 10000);
  function when(worker, states) {
    return new Promise(function (resolve) {
      if (!worker) return resolve('nenhum');
      function check() { if (states.indexOf(worker.state) >= 0) resolve(worker.state); }
      worker.addEventListener('statechange', check);
      check();
    });
  }
  async function refresh() {
    var sw = await (await fetch('/sw.js', { cache: 'no-store' })).text();
    var want = (/const CACHE = PREFIX \+ '([0-9a-f]+)'/.exec(sw) || [])[1];
    if (!want) return;
    var mine = (await caches.keys()).filter(function (k) { return k.indexOf('ad-kasper-shell:') === 0; });
    var other = mine.filter(function (k) { return k.slice(-want.length - 1) !== ':' + want; });
    var registration = await navigator.serviceWorker.getRegistration();
    if (registration && registration.active) {
      var current = other.length === 0 && mine.length > 0 && !registration.waiting;
      if (!current) {
        await registration.update();
        var next = registration.installing || registration.waiting;
        if (next && (await when(next, ['installed', 'activated', 'redundant'])) === 'installed') {
          next.postMessage('ad-kasper:ativar');
          await when(next, ['activated', 'redundant']);
        }
      }
    }
    // Sobras de uma versão antiga sem service worker (o worker novo, ao ativar, já apagou as dele).
    var left = (await caches.keys()).filter(function (k) { return k.indexOf('ad-kasper-shell:') === 0 && k.slice(-want.length - 1) !== ':' + want; });
    if (!(await navigator.serviceWorker.getRegistration())) { for (var i = 0; i < left.length; i++) await caches.delete(left[i]); }
  }
  (async function () {
    try {
      if ('serviceWorker' in navigator && window.caches) {
        if (navigator.locks) await navigator.locks.request('ad-kasper-atualizar', refresh); else await refresh();
      }
    } catch (error) { /* abre mesmo assim */ }
    go();
  })();
})();
</script>`

func updatePage(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	fmt.Fprint(w, updateHTML)
}

// Arquivos do aplicativo sempre completos e sem validação por data: o navegador não pode reaproveitar sozinho um arquivo
// trocado na atualização. O http.FileServer responde 304 (não modificado) quando o If-Modified-Since do navegador é
// igual ou mais novo que a data do arquivo, e um arquivo copiado preservando uma data antiga (cópia, ZIP, pendrive)
// pareceria "igual" ao anterior: o Chrome nunca veria o sw.js novo. Como o servidor é local, mandar tudo sempre não custa nada.
func revalidate(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		r.Header.Del("If-Modified-Since")
		r.Header.Del("If-None-Match")
		r.Header.Del("If-Range")
		w.Header().Set("Cache-Control", "no-cache")
		next.ServeHTTP(w, r)
	})
}

// Página mostrada por alguns segundos em cada monitor quando o operador pede "Identificar monitores".
func identifyPage(w http.ResponseWriter, r *http.Request) {
	n := r.URL.Query().Get("n")
	if len(n) != 1 || n[0] < '1' || n[0] > '9' {
		http.NotFound(w, r)
		return
	}
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	fmt.Fprintf(w, `<!doctype html><meta charset="utf-8"><title>AD Kasper identificar %s</title>
<body style="margin:0;background:#101a33;color:#fff;font:700 18vmin/1 'Segoe UI',Arial,sans-serif;display:grid;place-items:center;height:100vh;overflow:hidden;cursor:none">
<div style="text-align:center">%s<div style="font:600 5vmin 'Segoe UI',Arial,sans-serif;opacity:.8;margin-top:2vmin">AD Kasper</div></div>`, n, n)
}

func main() {
	// O Windows pode ter associações de arquivos diferentes para JavaScript.
	for extension, contentType := range map[string]string{
		".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".json": "application/json",
	} {
		if err := mime.AddExtensionType(extension, contentType); err != nil {
			log.Fatal(err)
		}
	}
	noOpen := flag.Bool("no-open", false, "Somente iniciar o servidor")
	flag.Parse()
	executable, err := os.Executable()
	if err != nil {
		log.Fatal(err)
	}
	root := filepath.Dir(executable)
	if _, err := os.Stat(filepath.Join(root, "index.html")); err != nil {
		log.Fatal("Extraia a pasta completa antes de abrir o AD Kasper.")
	}
	address := net.JoinHostPort("127.0.0.1", port)
	url := "http://" + address + "/"
	listener, err := net.Listen("tcp", address)
	if err != nil {
		fmt.Println("A porta local está ocupada. Se o AD Kasper já estiver aberto, use o painel existente.")
		fmt.Println("Pressione Enter para sair.")
		fmt.Scanln()
		return
	}
	files := revalidate(http.FileServer(http.Dir(root)))
	mux := http.NewServeMux()
	mux.Handle("/api/", displayAPI(address))
	mux.HandleFunc("/identificar.html", identifyPage)
	mux.HandleFunc("/atualizar", updatePage)
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		// FileServer redireciona /index.html para ./. O cache offline precisa do HTML.
		if r.URL.Path == "/index.html" {
			r.URL.Path = "/"
		}
		switch r.URL.Path {
		case "/", "/index.html", "/projetor.html", "/config.js", "/style.css", "/departamentos.css", "/sw.js":
			files.ServeHTTP(w, r)
		default:
			http.NotFound(w, r)
		}
	})
	for _, prefix := range []string{"/js/", "/css/", "/dados/"} {
		mux.HandleFunc(prefix, func(w http.ResponseWriter, r *http.Request) {
			ext := filepath.Ext(r.URL.Path)
			if ext != ".js" && ext != ".css" && ext != ".json" {
				http.NotFound(w, r)
				return
			}
			files.ServeHTTP(w, r)
		})
	}
	fmt.Println("AD Kasper | Mesa de projeção")
	fmt.Println("Abra", url, "no Google Chrome. Mantenha esta janela aberta durante o culto.")
	if !*noOpen && runtime.GOOS == "windows" {
		if err := openDesktop(url); err != nil {
			fmt.Println("Abra o endereço acima no navegador.")
		}
	}
	server := &http.Server{Handler: mux, ReadHeaderTimeout: 5 * time.Second}
	log.Fatal(server.Serve(listener))
}
