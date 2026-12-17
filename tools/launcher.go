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
var openDesktop = openDefaultBrowser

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
	files := http.FileServer(http.Dir(root))
	mux := http.NewServeMux()
	mux.Handle("/api/", displayAPI(address))
	mux.HandleFunc("/identificar.html", identifyPage)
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
