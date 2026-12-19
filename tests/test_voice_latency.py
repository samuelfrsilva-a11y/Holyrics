"""Latência do acompanhamento do canto: da chegada da evidência textual ao telão atualizado.

O reconhecedor é simulado: a transcrição chega ao aplicativo no instante em que o teste a entrega. Por isso a medida
é só do atraso do aplicativo (decisão + envio + pintura na janela de projeção). O atraso do reconhecimento do
navegador (até o Chrome ou o Edge entregar a transcrição) não existe aqui e não pode ser medido sem áudio real.
Relógio real, sem `page.clock`. O resultado também é gravado em `tests/latencia-resultado.json` quando LATENCY_OUT existe.
"""
import json
import os
import statistics
import unittest

from playwright.sync_api import expect

from test_voice import VoiceCase

TRIALS = int(os.getenv('LATENCY_TRIALS', '40'))


def summary(values):
    ordered = sorted(values)
    p95 = ordered[min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))]
    return {'n': len(ordered), 'mediana_ms': round(statistics.median(ordered), 2), 'p95_ms': round(p95, 2), 'pior_ms': round(ordered[-1], 2),
            'melhor_ms': round(ordered[0], 2)}


class LatencyTest(VoiceCase):
    def setUp(self):  # sem relógio simulado: o que importa aqui é o tempo de verdade
        self.errors = []
        self.ctx = self.make_context()
        self.page = self.ctx.new_page()
        self.page.goto(self.url)
        expect(self.page.locator('#bStatus')).to_contain_text('disponível offline')
        expect(self.page.locator('#projStatus')).to_contain_text('conectada')
        self.screen = next(p for p in self.ctx.pages if p.url.split('#')[0].endswith('/projetor.html'))

    def measure(self, final):
        page, screen = self.page, self.screen
        if not page.evaluate('H.voice.snapshot().listening'):
            self.listen()
            self.say('Harpa Cristã quinze')
        else:
            page.evaluate('H.rail.go(0)')               # segunda rodada: volta à primeira estrofe
        page.wait_for_function("H.state.slide && H.state.slide.label === 'Estrofe 1 de 4'", timeout=8000)
        texts = page.evaluate("H.rail.meta().slides.map((s) => s.blocks[0].text.replace(/\\n/g, ' '))")
        first_words = lambda i: ' '.join(texts[i].split()[:3]).lower()
        screen.evaluate("""() => { if (window.__observer) window.__observer.disconnect(); window.__paint = []; const stage = document.getElementById('stage');
          window.__observer = new MutationObserver(() => __paint.push([performance.timeOrigin + performance.now(), stage.innerText.toLowerCase()]))
            .observe(stage, { subtree: true, childList: true, characterData: true, attributes: true }); }""")
        decide, paint, total = [], [], []
        for k in range(TRIALS):
            page.evaluate('H.rail.go(0)')
            screen.wait_for_function('([m]) => document.getElementById("stage").innerText.toLowerCase().includes(m)', arg=[first_words(0)], timeout=5000)
            page.wait_for_timeout(120)
            words = texts[0].split()
            self.say(' '.join(words[:-1]), final=False)         # falta a última palavra: nada acontece
            page.wait_for_timeout(60)
            self.assertEqual(page.evaluate('H.state.slide.label'), 'Estrofe 1 de 4', f'o prefixo já avançou na tentativa {k}')
            screen.evaluate('window.__paint.length = 0')
            started, decided = page.evaluate("""([text, final]) => { const t = performance.timeOrigin + performance.now(); __sr.say(text, final);
              return [t, performance.timeOrigin + performance.now()]; }""", [' '.join(words), final])
            screen.wait_for_function('([m]) => __paint.some((p) => p[1].includes(m))', arg=[first_words(1)], timeout=5000)
            painted = screen.evaluate('([m]) => __paint.find((p) => p[1].includes(m))[0]', [first_words(1)])
            if not final:
                self.say(' '.join(words), final=True)              # fecha o resultado: o próximo ensaio é uma fala nova
            decide.append(decided - started)
            paint.append(painted - decided)
            total.append(painted - started)
        return {'evidencia_ate_decisao_e_envio': summary(decide), 'decisao_ate_pintura_no_telao': summary(paint), 'total': summary(total)}

    def test_latency_from_sufficient_text_to_the_projection_window(self):
        result = {'parcial_completo': self.measure(False)}
        print('\nlatência (ms), parcial completo e inequívoco:', json.dumps(result['parcial_completo'], ensure_ascii=False))
        result['resultado_final'] = self.measure(True)
        print('latência (ms), resultado final:', json.dumps(result['resultado_final'], ensure_ascii=False))
        for mode in ('parcial_completo', 'resultado_final'):
            self.assertLess(result[mode]['total']['p95_ms'], 500, mode)
        # O custo de CPU de uma decisão (por evento de transcrição) em três tamanhos de estrofe.
        cost = self.page.evaluate("""() => {
          const slides = H.rail.meta().slides, P = H.voiceAdapt.tracker('song').params();
          const sizes = {}, words = (s) => H.auto.unit(s).exp;
          for (const [name, i] of [['curta', 0], ['media', 2], ['longa', 6]]) {
            const heard = words(slides[i]).slice(0, -1), t0 = performance.now(); let n = 0;
            while (performance.now() - t0 < 400) { H.auto.judge(slides, i, heard, P); n++; }
            sizes[name] = { palavras: heard.length + 1, ms_por_decisao: +((performance.now() - t0) / n).toFixed(3) };
          }
          const noise = []; for (let k = 0; k < 120; k++) noise.push('palavra' + (k % 17));
          const t1 = performance.now(); let m = 0;
          while (performance.now() - t1 < 400) { H.auto.judge(slides, 0, noise, P); m++; }
          sizes.fala_sem_relacao_120_palavras = { ms_por_decisao: +((performance.now() - t1) / m).toFixed(3) };
          return sizes;
        }""")
        result['custo_da_decisao'] = cost
        print('custo de CPU por decisão:', json.dumps(cost, ensure_ascii=False))
        out = os.getenv('LATENCY_OUT')
        if out:
            with open(out, 'w', encoding='utf-8') as handle:
                json.dump(result, handle, ensure_ascii=False, indent=1)


if __name__ == '__main__':
    unittest.main()
