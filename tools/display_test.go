package main

import "testing"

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
