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

var openDesktop = openDefaultBrowser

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
