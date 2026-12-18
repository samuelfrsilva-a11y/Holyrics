"""Interpretação de referências bíblicas faladas, medida em milhares de frases geradas (texto, sem áudio).

As métricas saem no log do teste. São resultados de TEXTO: o reconhecedor real (microfone, sotaque, ruído)
é outra camada e só se mede com áudio de verdade.
"""
import statistics
import unittest

import nlu_corpus as corpus
from test_voice import VoiceCase
from playwright.sync_api import expect

BATCH = """(texts) => texts.map((t) => {
  const t0 = performance.now();
  const i = H.nlu.parse(t);
  const ms = performance.now() - t0;
  const ref = i.ref || null;
  return { type: i.type, ref: ref && [ref.bi, ref.ch, ref.v1 ?? null, ref.v2 ?? null], number: i.number ?? null, uncertain: !!i.uncertain, ms };
})"""


class CorpusTest(VoiceCase):
    def run_batch(self, texts):
        return self.page.evaluate(BATCH, texts)

    def score(self, cases):
        """Devolve (acertos, erros, projeções erradas)."""
        results = self.run_batch([c[0] for c in cases])
        hits, misses = 0, []
        for (text, expected, cat), got in zip(cases, results):
            wanted = list(expected)
            ok = got['type'] == 'bible' and got['ref'] == wanted
            ok = ok or (expected[2] is None and got['type'] in ('bible', 'incomplete') and got['ref'] and got['ref'][:2] == wanted[:2])
            if ok:
                hits += 1
            else:
                misses.append((cat, text, wanted, got['type'], got['ref']))
        return hits, misses, results

    def test_generated_references_across_all_66_books(self):
        cases = corpus.make_cases() + corpus.chapter_cases()
        books = {c[1][0] for c in cases}
        self.assertEqual(len(books), 66)
        hits, misses, results = self.score(cases)
        wrong = [m for m in misses if m[3] == 'bible']
        times = sorted(r['ms'] for r in results)
        print(f'\n[texto] {len(cases)} frases em 66 livros: {hits} corretas ({100 * hits / len(cases):.2f}%), '
              f'{len(misses)} não reconhecidas ou erradas, {len(wrong)} com referência trocada; '
              f'latência média {statistics.mean(times):.3f} ms, p99 {times[int(len(times) * 0.99)]:.3f} ms')
        self.assertLess(len(wrong), 1, wrong[:5])
        self.assertGreaterEqual(hits / len(cases), 0.995, misses[:8])
        self.assertLess(times[int(len(times) * 0.99)], 5)

    def test_all_640_hymns_are_found_and_never_taken_for_a_chapter(self):
        cases = corpus.hymn_cases()
        results = self.run_batch([c[0] for c in cases])
        wrong = [(c[0], c[1], r['type'], r.get('number')) for c, r in zip(cases, results) if not (r['type'] == 'harpa' and r['number'] == c[1])]
        numbers = {c[1] for c in cases}
        print(f'\n[texto] {len(cases)} frases pedindo hinos ({len(numbers)} hinos diferentes): {len(cases) - len(wrong)} certas ({100 * (len(cases) - len(wrong)) / len(cases):.2f}%)')
        self.assertEqual(len(numbers), 640)
        self.assertEqual(wrong[:6], [])

    def test_a_whole_service_mixing_verses_hymns_and_small_talk(self):
        results = self.page.evaluate("""(texts) => texts.map((t) => { const i = H.nlu.parse(t); return { type: i.type, ref: i.ref ? [i.ref.bi, i.ref.ch, i.ref.v1 ?? null] : null, number: i.number ?? null, uncertain: !!i.uncertain }; })""",
                                     [c[0] for c in corpus.SERVICE])
        for (text, expected), got in zip(corpus.SERVICE, results):
            with self.subTest(text):
                if expected is None:
                    self.assertNotIn(got['type'], ('bible', 'harpa'), got)
                elif expected[0] == 'harpa':
                    self.assertEqual((got['type'], got['number']), ('harpa', expected[1]))
                else:
                    self.assertEqual((got['type'], got['ref']), ('bible', list(expected[1:])))

    def test_collective_learning_generalises_to_other_voices_without_false_matches(self):
        import random
        rng = random.Random(3)
        swap = {'z': 's', 'ç': 's', 'ss': 's'}
        lessons, probes, other = [], [], []
        for k in range(120):
            bi = rng.randrange(66)
            name = rng.choice(corpus.BOOKS[bi][2]).split()[-1]
            ch, v = rng.randint(1, corpus.BOOKS[bi][1]), rng.randint(1, 25)
            heard = f'{name.lower().replace("z", "s")}x {corpus.words(ch).replace("z", "s")} {corpus.words(v).replace("z", "s")}'.replace('ex ', 'e ')
            lessons.append((heard, bi, ch, v))
            # Outra voz, mesma confusão do reconhecedor, com palavras em volta.
            probes.append((rng.choice(['', 'irmãos vamos abrir em ', 'agora ', 'abram em ']) + heard + rng.choice(['', ' por favor', ' amém']), bi, ch, v))
        result = self.page.evaluate("""({ lessons, probes, negatives }) => {
          H.voiceLearn.clear();
          for (const [text, bi, ch, v] of lessons) H.voiceLearn.learnPhrase(text, { type: 'bible', ref: { bi, ch, v1: v, v2: null } }, 2);
          let hit = 0, wrong = 0;
          for (const [text, bi, ch, v] of probes) {
            const m = H.voiceLearn.match([text]);
            if (m && m.ref.bi === bi && m.ref.ch === ch && m.ref.v1 === v) hit++; else if (m) wrong++;
          }
          let false_ = 0;
          for (const t of negatives) if (H.voiceLearn.match([t])) false_++;
          const stats = H.voiceLearn.stats();
          H.voiceLearn.clear();
          return { hit, wrong, false_, stats };
        }""", {'lessons': lessons, 'probes': probes, 'negatives': corpus.NEGATIVES})
        print(f'\n[aprendizado] {len(lessons)} correções, {len(probes)} falas de "outras vozes": {result["hit"]} reconhecidas ({100 * result["hit"] / len(probes):.1f}%), '
              f'{result["wrong"]} trocadas, {result["false_"]} falsos positivos em {len(corpus.NEGATIVES)} conversas')
        self.assertGreaterEqual(result['hit'] / len(probes), 0.9)
        self.assertEqual(result['false_'], 0)
        self.assertLessEqual(result['wrong'], 1)

    def test_misheard_names_and_numbers_still_find_the_verse(self):
        cases = corpus.noisy_cases()
        hits, misses, _ = self.score(cases)
        print(f'\n[texto] {len(cases)} frases com erro de transcrição: {hits} corretas ({100 * hits / len(cases):.2f}%)')
        self.assertEqual(misses[:5], [])

    def test_conversation_without_a_reference_is_never_a_verse(self):
        results = self.run_batch(corpus.NEGATIVES)
        false = [(t, r['ref']) for t, r in zip(corpus.NEGATIVES, results) if r['type'] == 'bible' and not t.lower().startswith(('não', 'nunca'))]
        refused = [(t, r['type']) for t, r in zip(corpus.NEGATIVES, results) if t.lower().startswith(('não', 'nunca')) and r['type'] == 'bible']
        print(f'\n[texto] {len(corpus.NEGATIVES)} frases sem referência: {len(false)} falsos positivos')
        self.assertEqual(false, [])
        self.assertEqual(refused, [])

    def test_ambiguity_prefers_the_compound_number(self):
        # "vinte e quatro" é o capítulo 24, e não 20:4; para 20:4 é preciso separar ("vinte, quatro" com versículo).
        cases = {
            'Lucas vinte e quatro': (41, 24, None, None),
            'Lucas vinte versículo quatro': (41, 20, 4, None),
            'Lucas capítulo vinte e quatro': (41, 24, None, None),
            'Lucas 20 4': (41, 20, 4, None),
            'Lucas 20:4': (41, 20, 4, None),
            'Lucas treze e quatro': (41, 13, 4, None),
            'Salmo cento e dezenove versículo cento e cinco': (18, 119, 105, None),
            'Salmo cento e dezenove cento e cinco': (18, 119, 105, None),
        }
        results = self.run_batch(list(cases))
        for (text, expected), got in zip(cases.items(), results):
            with self.subTest(text):
                self.assertEqual(got['type'] in ('bible', 'incomplete'), True, (text, got))
                self.assertEqual(tuple(got['ref'])[:3], expected[:3], (text, got))

    def test_the_ten_examples_from_the_request(self):
        for text in [
            'Vamos abrir em Lucas 5 4.', 'Vamos abrir no livro de Lucas capítulo 5 versículo 4.', 'Vamos abrir em Lucas 5 e 4.',
            'Vamos abrir Lucas 5 e 4.', 'Vamos abrir no Evangelho de Lucas capítulo 5 e versículo 4.', 'Lucas cinco quatro.',
            'Lucas cinco verso quatro.', 'Evangelho segundo Lucas, capítulo de número cinco, versículo de número quatro.',
            'Irmãos, quem encontrou Lucas capítulo cinco, acompanhe comigo o versículo quatro.', 'Lucas cinco, a partir do verso quatro.',
        ]:
            with self.subTest(text):
                got = self.run_batch([text])[0]
                self.assertEqual((got['type'], got['ref']), ('bible', [41, 5, 4, None]))

    def test_other_ways_of_saying_it(self):
        cases = {
            'Lucas, capítulo cinco, verso quatro': (41, 5, 4, None),
            'no Evangelho de Lucas, no capítulo cinco, no versículo quatro': (41, 5, 4, None),
            'Lucas cinco ponto quatro': (41, 5, 4, None),
            'Lucas 5 versículos 4 e 5': (41, 5, 4, 5),
            'abram em Lucas capítulo 5 verso 4 até o 7': (41, 5, 4, 7),
            'Lucas capítulo cinco, é, versículo, quatro': (41, 5, 4, None),
            'Lucas Lucas capítulo cinco versículo quatro': (41, 5, 4, None),
            'Lucas capítulo quinto versículo quarto': (41, 5, 4, None),
            'Mateus cap 5 vers 3': (39, 5, 3, None),
            'Mateus cinco três ao doze': (39, 5, 3, 12),
            'Segundo de Timóteo capítulo três versículo dezesseis': (54, 3, 16, None),
            '1 Co 13 4': (45, 13, 4, None),
            'Romanos capítulo doze e versículo um e dois': (44, 12, 1, 2),
            'Lucas capítulo cinco versículo seis, desculpa, quatro': (41, 5, 4, None),
            'Apocalipse vinte e dois e vinte e um': (65, 22, 21, None),
        }
        results = self.run_batch(list(cases))
        for (text, expected), got in zip(cases.items(), results):
            with self.subTest(text):
                self.assertEqual((got['type'], got['ref']), ('bible', list(expected)))

    def test_uncertain_readings_ask_before_projecting(self):
        # Nome aproximado ou número solto no meio da conversa pedem confirmação; o pedido claro não.
        texts = ['Lukas capítulo cinco versículo quatro', 'Hoje na reunião eu li Lucas 5 4 e gostei', 'Vamos abrir em Lucas capítulo cinco versículo quatro']
        got = self.run_batch(texts)
        self.assertEqual([r['uncertain'] for r in got], [True, True, False])


class FragmentedSpeechTest(VoiceCase):
    def test_book_chapter_and_verse_said_in_pieces(self):
        self.listen(auto=True)
        for pieces, expected in corpus.FRAGMENTS:
            with self.subTest(pieces):
                for piece in pieces:
                    self.say(piece)
                    self.page.clock.fast_forward(900)
                self.page.clock.fast_forward(2500)
                name = self.page.evaluate('(bi) => H.bible.bookName(bi)', expected[0])
                label = f'{name} {expected[1]}:{expected[2]}'
                self.expect_shown(label)

    def test_verse_after_a_pause_completes_the_chapter_already_open(self):
        self.listen(auto=True)
        self.utter('Vamos abrir em João capítulo três', wait=4000)
        self.expect_shown('João 3:1')
        self.utter('versículo dezesseis', wait=4000)
        self.expect_shown('João 3:16')

    def test_a_lone_number_long_after_the_chapter_is_ignored(self):
        self.listen(auto=True)
        self.utter('Vamos abrir em João capítulo três', wait=4000)
        self.expect_shown('João 3:1')
        self.page.clock.fast_forward(30000)
        self.utter('dezesseis', wait=3000)
        self.assertIsNone(self.proposal())

    def test_nonexistent_reference_is_refused(self):
        self.listen(auto=True)
        self.utter('Vamos abrir em Lucas capítulo noventa e nove versículo quatro')
        self.expect_nothing()


if __name__ == '__main__':
    unittest.main()
