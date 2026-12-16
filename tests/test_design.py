"""Painel redesenhado: prévia separada da saída, fundos, roteiro, seletor de livro, teclado e medidas."""
import os
import sys
import unittest
from pathlib import Path

from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_voice import VoiceCase  # noqa: E402


class DesignCase(VoiceCase):
    def prepare(self, text):
        """Digita no campo único e deixa passar a espera da preparação automática."""
        self.page.fill('#bRef', text)
        self.page.clock.fast_forward(400)

    def sent(self):
        return self.page.evaluate('__log.length')

    def project(self, text):
        self.prepare(text)
        expect(self.page.locator('#bHint')).to_contain_text('Preparado')
        self.page.press('#bRef', 'Enter')


class PreparationVersusOutputTest(DesignCase):
    def test_preparing_never_changes_the_output_and_confirming_sends_once(self):
        self.project('sl 23:1')
        self.expect_shown('Salmos 23:1 – ACF')
        base = self.sent()
        stage = self.screen.evaluate("document.querySelector('.stage').className")
        self.assertIn('theme-arco', stage)

        # Preparar Gênesis 1:1, experimentar outro fundo e incluir no roteiro: nada disso vai ao telão.
        self.prepare('gn 1:1')
        expect(self.page.locator('#bHint')).to_contain_text('Preparado')
        expect(self.page.locator('#preview .ref')).to_contain_text('Gênesis 1:1')
        expect(self.page.locator('#onAir')).to_have_text('No telão · Salmos 23:1')
        expect(self.page.locator('#bVerses .vrow.sel b')).to_have_text('1')
        self.page.click('#recentWalls [aria-label="Fundo Lago"]')
        self.assertEqual(self.page.evaluate('H.state.wallpaper.id'), 'img-arco')
        self.page.click('#bAdd')
        self.page.click('[data-dest="culto"]')
        expect(self.page.locator('#roteiroList')).to_contain_text('Gênesis 1:1')
        self.page.wait_for_timeout(200)
        self.assertEqual(self.shown(), 'Salmos 23:1')
        self.assertEqual(self.sent(), base)
        self.assertIn('theme-arco', self.screen.evaluate("document.querySelector('.stage').className"))
        self.expect_shown('Salmos 23:1 – ACF')

        # Enter confirma uma única vez, com o fundo preparado; a repetição é ignorada.
        self.page.press('#bRef', 'Enter')
        self.expect_shown('Gênesis 1:1 – ACF')
        self.assertEqual(self.page.evaluate('H.state.wallpaper.id'), 'img-lago')
        self.assertNotIn('theme-arco', self.screen.evaluate("document.querySelector('.stage').className"))
        self.page.press('#bRef', 'Enter')
        self.page.keyboard.down('Enter')
        self.page.keyboard.down('Enter')
        self.page.keyboard.up('Enter')
        self.assertEqual(self.sent(), base + 1)

    def test_next_and_previous_move_from_the_screen_and_keep_the_preparation(self):
        self.project('sl 23:1')
        self.expect_shown('Salmos 23:1 – ACF')
        self.prepare('sl 23:4')
        expect(self.page.locator('#preview .ref')).to_contain_text('Salmos 23:4')
        self.page.click('#cNext')
        self.expect_shown('Salmos 23:2 – ACF')  # anda do que está no telão, não projeta a seleção preparada
        expect(self.page.locator('#preview .ref')).to_contain_text('Salmos 23:4')
        expect(self.page.locator('#bVerses .vrow.sel b')).to_have_text('4')
        self.page.click('#cPrev')
        self.expect_shown('Salmos 23:1 – ACF')
        self.page.click('#cProject')
        self.expect_shown('Salmos 23:4 – ACF')
        self.page.click('#cNext')  # sem preparação pendente, volta a andar pelo mesmo capítulo
        self.expect_shown('Salmos 23:5 – ACF')

    def test_status_text_tells_waiting_live_and_covered_apart(self):
        expect(self.page.locator('#projStatus')).to_contain_text('em espera')
        self.project('sl 23:1')
        expect(self.page.locator('#projStatus')).to_contain_text('ao vivo')
        self.page.click('#cBlack')
        expect(self.page.locator('#projStatus')).to_contain_text('coberta')
        expect(self.page.locator('#projStatus')).to_have_attribute('data-mode', 'cover')
        self.page.click('#cBlack')
        self.page.click('#cClear')
        expect(self.page.locator('#projStatus')).to_contain_text('em espera')

    def test_hymn_prepared_from_the_list_shows_in_the_preview_only(self):
        self.tile(15)
        expect(self.page.locator('#preview .ref')).to_contain_text('Harpa Cristã 15')
        self.assertIsNone(self.shown())
        expect(self.page.locator('#projStatus')).to_contain_text('em espera')
        self.page.click('#cProject')
        self.expect_shown('Harpa Cristã 15')
        expect(self.page.locator('#onAir')).to_be_hidden()

    def test_nothing_prepared_means_enter_and_the_button_say_so(self):
        self.page.click('#cProject')
        expect(self.page.locator('#toast')).to_contain_text('Escolha um versículo')
        self.assertIsNone(self.shown())

    def test_opening_the_page_never_asks_for_the_microphone(self):
        self.assertEqual(self.page.evaluate('__sr.gum'), 0)
        self.assertEqual(self.page.evaluate('__sr.starts'), 0)
        self.assertEqual(self.page.locator('.qfield #btnVoice').count(), 1)  # o acionador mora no campo de busca


class SearchFieldTest(DesignCase):
    def test_reference_limits_words_and_results(self):
        self.prepare('jo 99:1')
        expect(self.page.locator('#bHint')).to_contain_text('Fora dos limites')
        self.prepare('jo 3:99')
        expect(self.page.locator('#bHint')).to_contain_text('Fora dos limites')
        self.page.press('#bRef', 'Enter')
        expect(self.page.locator('#toast')).to_contain_text('fora dos limites')
        self.assertIsNone(self.shown())
        self.prepare('jo 3:16-18')
        expect(self.page.locator('#bHint')).to_contain_text('Preparado')
        expect(self.page.locator('#bVerses .vrow.sel')).to_have_count(3)
        self.prepare('livro 1 capítulo 2')
        self.page.press('#bRef', 'Enter')
        expect(self.page.locator('#bResults')).to_be_visible()
        row = self.page.locator('#bResults .res-row').first
        expect(row).to_be_visible()
        row.click()
        expect(self.page.locator('#bVerses .vrow.sel')).to_have_count(1)  # prepara, não projeta
        self.assertIsNone(self.shown())
        self.assertEqual(self.sent(), 0)

    def test_book_suggestions_and_escape_clear_the_field_not_the_output(self):
        self.project('sl 23:1')
        self.page.fill('#bRef', 'sal')
        expect(self.page.locator('#bSuggest button').first).to_contain_text('Salmos')
        self.page.keyboard.press('Escape')
        expect(self.page.locator('#bRef')).to_have_value('')
        self.assertEqual(self.shown(), 'Salmos 23:1')

    def test_arrow_keys_walk_the_verses_and_held_enter_projects_once(self):
        self.page.locator('#bVerses .vrow').nth(2).click()
        expect(self.page.locator('#bVerses .vrow.sel b')).to_have_text('3')
        self.page.keyboard.press('ArrowDown')
        expect(self.page.locator('#bVerses .vrow').nth(3)).to_be_focused()
        self.page.keyboard.press('ArrowUp')
        expect(self.page.locator('#bVerses .vrow').nth(2)).to_be_focused()
        base = self.sent()
        self.page.keyboard.down('Enter')
        self.page.keyboard.down('Enter')
        self.page.keyboard.down('Enter')
        self.page.keyboard.up('Enter')
        self.page.wait_for_timeout(200)
        self.assertEqual(self.sent(), base + 1)
        self.expect_shown('Gênesis 1:3')


class FocusAndFailureTest(DesignCase):
    def test_typing_in_the_field_never_triggers_screen_shortcuts(self):
        self.page.click('#bRef')
        self.page.keyboard.type('bwa+-?', delay=10)
        expect(self.page.locator('#bRef')).to_have_value('bwa+-?')
        self.assertEqual(self.page.evaluate('H.state.screen'), 'normal')
        self.assertFalse(self.page.evaluate('H.auto.running'))
        expect(self.page.locator('#modal.on')).to_have_count(0)
        self.assertEqual(self.page.evaluate('__sr.gum'), 0)

    def test_an_unavailable_edition_leaves_the_panel_usable(self):
        self.ctx.close()
        self.ctx = self.browser.new_context(viewport={'width': 1366, 'height': 768})
        self.ctx.on('page', lambda p: p.on('pageerror', lambda err: self.errors.append(str(err))))
        self.ctx.route('https://cdn.jsdelivr.net/**', lambda r: r.fulfill(status=500, body='erro'))
        self.page = self.ctx.new_page()
        self.page.goto(self.url)
        expect(self.page.locator('#bRetry')).to_be_visible()
        expect(self.page.locator('#bVerses')).to_contain_text('HTTP 500')
        self.page.fill('#bRef', 'gn 1:1')
        expect(self.page.locator('#bHint')).to_contain_text('Carregando')
        self.page.click('#bTitle')
        expect(self.page.locator('#toast')).to_contain_text('Aguarde')
        self.page.click('#tabs [data-tab="harpa"]')  # o resto do painel continua funcionando
        self.page.locator('#pane-harpa .tile[data-k="2"]').click()
        expect(self.page.locator('#preview .ref')).to_contain_text('Harpa Cristã 2')
        self.errors = [e for e in self.errors if 'Failed to load resource' not in e]


class BookPickerTest(DesignCase):
    def test_psalm_150_without_paging(self):
        self.page.click('#bTitle')
        expect(self.page.locator('#bPicker')).to_be_visible()
        self.page.fill('#bPickQ', 'sl')
        self.page.press('#bPickQ', 'Enter')
        expect(self.page.locator('#bPickBook')).to_have_text('Salmos')
        self.page.locator('#bPickChaps .chap[data-i="149"]').click()
        expect(self.page.locator('#bTitleText')).to_have_text('Salmos 150')
        expect(self.page.locator('#bPicker')).to_be_hidden()
        expect(self.page.locator('#bTitle')).to_be_focused()
        self.page.click('#bChapNext')  # fim da Bíblia não é aqui: segue para o próximo livro
        expect(self.page.locator('#bTitleText')).to_have_text('Provérbios 1')

    def test_cancelling_restores_selection_focus_and_scroll(self):
        self.prepare('lc 12:6')
        expect(self.page.locator('#bHint')).to_contain_text('Preparado')
        self.page.evaluate("document.querySelector('#bVerses').scrollTop = 120")
        top = self.page.evaluate("document.querySelector('#bVerses').scrollTop")
        self.page.focus('#bTitle')
        self.page.click('#bTitle')
        self.page.locator('#bBooks .bk[data-i="42"]').click()  # só olha o João: nada muda até escolher um capítulo
        self.page.keyboard.press('Escape')
        expect(self.page.locator('#bPicker')).to_be_hidden()
        expect(self.page.locator('#bTitleText')).to_have_text('Lucas 12')
        expect(self.page.locator('#bVerses .vrow.sel b')).to_have_text('6')
        expect(self.page.locator('#bTitle')).to_be_focused()
        self.assertEqual(self.page.evaluate("document.querySelector('#bVerses').scrollTop"), top)
        self.assertNotIn('<clear>', self.log())  # o Esc do seletor não leva ao papel de parede


class CompareAndVersionTest(DesignCase):
    def test_two_real_translations_side_by_side(self):
        self.page.click('#bVerBtn')
        self.page.click('#bVers [data-v="nvi"]')
        expect(self.page.locator('#bVerLabel')).to_have_text('NVI')
        self.page.click('#bCmp')
        expect(self.page.locator('#bVers2')).to_be_visible()
        self.page.click('#bVers2 [data-v="aa"]')
        expect(self.page.locator('#bVerses .vrow').first.locator('.v2')).to_contain_text('AA')
        self.project('sl 23:1')
        expect(self.screen.locator('.block')).to_have_count(2)
        self.assertIn('wide', self.screen.evaluate("document.querySelector('.stage').className"))


class ArcoThemeTest(DesignCase):
    def metrics(self):
        return self.screen.evaluate("""() => {
          const stage = document.querySelector('.stage'), content = document.querySelector('.content');
          const s = stage.getBoundingClientRect(), c = content.getBoundingClientRect();
          return { cls: stage.className, left: (c.left - s.left) / s.width, width: c.width / s.width,
                   overflow: content.scrollHeight > content.clientHeight + 1 || content.scrollWidth > content.clientWidth + 1,
                   color: getComputedStyle(content).color, align: getComputedStyle(content).textAlign };
        }""")

    def test_short_verse_sits_on_the_wall_and_long_text_gets_a_surface(self):
        self.project('sl 23:1')
        self.expect_shown('Salmos 23:1')
        m = self.metrics()
        self.assertIn('theme-arco', m['cls'])
        self.assertNotIn('wide', m['cls'])
        self.assertAlmostEqual(m['left'], 0.05, delta=0.01)
        self.assertAlmostEqual(m['width'], 0.52, delta=0.02)
        self.assertEqual(m['align'], 'left')
        self.assertEqual(m['color'], 'rgb(58, 43, 26)')
        self.assertFalse(m['overflow'])
        self.project('lc 12:1-59')
        self.expect_shown('Lucas 12:1-59')
        m = self.metrics()
        self.assertIn('wide', m['cls'])
        self.assertFalse(m['overflow'])
        self.assertGreater(m['width'], 0.8)

    def test_customised_font_and_colour_are_respected(self):
        self.page.evaluate("() => { H.state.style = { ...H.state.style, color: '#ff0000', align: 'right' }; H.ls.set('style', H.state.style); H.send(); }")
        self.project('sl 23:1')
        self.expect_shown('Salmos 23:1')
        m = self.metrics()
        self.assertEqual(m['color'], 'rgb(255, 0, 0)')
        self.assertEqual(m['align'], 'right')

    def test_preview_uses_the_same_rule_as_the_output(self):
        self.project('lc 12:1-59')
        self.expect_shown('Lucas 12:1-59')
        self.assertIn('wide', self.page.evaluate("document.querySelector('#preview').className"))


class WallpaperTest(DesignCase):
    def test_new_walls_are_registered_and_choice_survives_reload(self):
        ids = self.page.evaluate('H.WALLS.slice(0, 3).map((w) => w.id)')
        self.assertEqual(ids, ['img-arco', 'img-lago', 'img-nuvens'])
        self.assertTrue(self.page.evaluate("H.asset('lago').startsWith('data:image/webp;base64,')"))
        self.page.click('#tabs [data-tab="parede"]')
        self.page.locator('#pane-parede .thumb[data-id="img-nuvens"]').click()
        expect(self.page.locator('#recentWalls .rthumb.on')).to_have_attribute('aria-label', 'Fundo Nuvens')
        self.page.reload()
        expect(self.page.locator('#projStatus')).to_contain_text('conectada')
        self.page.wait_for_function("H.state.wallpaper.id === 'img-nuvens'")
        expect(self.page.locator('#recentWalls .rthumb')).to_have_count(3)
        expect(self.page.locator('#recentWalls .rthumb').first).to_have_attribute('aria-label', 'Fundo Nuvens')

    def test_a_previous_choice_is_kept(self):
        self.page.evaluate("async () => { await H.idb.set('wp_current', H.WALLS.find((w) => w.id === 'css-2')); }")
        self.page.reload()
        expect(self.page.locator('#projStatus')).to_contain_text('conectada')
        self.page.wait_for_function("H.state.wallpaper.id === 'css-2'")

    def test_images_work_without_network_after_the_first_load(self):
        self.page.wait_for_function('!!navigator.serviceWorker.controller')
        self.ctx.set_offline(True)
        self.page.reload()
        expect(self.page.locator('#bStatus')).to_contain_text('offline')
        expect(self.page.locator('#recentWalls .rthumb')).to_have_count(3)
        self.assertTrue(self.page.evaluate("H.asset('arco').startsWith('data:image/webp;base64,')"))
        self.assertNotEqual(self.page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--paisagem')"), '')


class RoteiroCardTest(DesignCase):
    def test_card_lists_real_items_and_prepares_them_without_projecting(self):
        expect(self.page.locator('#roteiroList')).to_contain_text('sem itens')
        self.prepare('jo 3:16')
        self.page.press('#roteiroAdd', 'Enter')
        self.page.click('[data-dest="culto"]')
        expect(self.page.locator('#roteiroList .rname')).to_have_count(1)
        self.page.locator('#roteiroList .rname').click()
        expect(self.page.locator('#preview .ref')).to_contain_text('João 3:16')
        self.assertIsNone(self.shown())
        self.page.locator('#roteiroList .rplay').click()
        self.expect_shown('João 3:16')


class ResponsiveTest(DesignCase):
    def open_at(self, width, height):
        self.ctx.close()
        self.ctx = self.make_context(width, height)
        self.page = self.ctx.new_page()
        self.page.goto(self.url)
        expect(self.page.locator('#bStatus')).to_contain_text('disponível offline')
        self.page.evaluate("() => { window.__log = []; H.on('slide', (s) => __log.push(s && s.label)); }")

    def test_reference_proportions_and_nothing_overflows(self):
        for width, height in ((1672, 941), (1920, 1080), (1366, 768)):
            with self.subTest(size=f'{width}x{height}'):
                self.open_at(width, height)
                boxes = self.page.evaluate("""() => {
                  const r = (s) => { const b = document.querySelector(s).getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; };
                  return { side: r('#side'), center: r('#center'), cards: r('.preview-card'), preview: r('#preview'), project: r('#cProject'),
                           fundos: r('.fundos'), roteiro: r('.roteiro'), overflow: document.documentElement.scrollWidth > innerWidth };
                }""")
                self.assertFalse(boxes['overflow'])
                total = boxes['roteiro'][0] + boxes['roteiro'][2] - boxes['side'][0]
                self.assertAlmostEqual(boxes['side'][2] / total, 280 / 1647, delta=0.012)
                self.assertAlmostEqual(boxes['center'][2] / total, 483 / 1647, delta=0.012)
                self.assertAlmostEqual(boxes['cards'][2] / total, 862 / 1647, delta=0.012)
                self.assertAlmostEqual(boxes['fundos'][2] / (boxes['fundos'][2] + boxes['roteiro'][2]), 0.6, delta=0.03)
                self.assertAlmostEqual(boxes['preview'][2] / boxes['preview'][3], 16 / 9, delta=0.02)
                for name in ('project', 'preview'):
                    left, top, w, h = boxes[name]
                    self.assertGreaterEqual(left, 0); self.assertGreaterEqual(top, 0)
                    self.assertLessEqual(left + w, width); self.assertLessEqual(top + h, height)
                for selector in ('#cPrev', '#cProject', '#cNext', '#cClear', '#cBlack', '#bRef', '#bAdd', '#bCmp', '#btnProj'):
                    expect(self.page.locator(selector)).to_be_visible()
                    box = self.page.locator(selector).bounding_box()
                    self.assertLessEqual(box['x'] + box['width'], width + 1, selector)
                    self.assertLessEqual(box['y'] + box['height'], height + 1, selector)

    def test_phone_collapses_the_menu_and_switches_between_reading_and_preview(self):
        self.open_at(390, 844)
        self.assertFalse(self.page.evaluate('document.documentElement.scrollWidth > innerWidth'))
        expect(self.page.locator('#side')).not_to_be_in_viewport()
        expect(self.page.locator('#preview')).to_be_hidden()
        self.page.fill('#bRef', 'sl 23:1')
        expect(self.page.locator('#bHint')).to_contain_text('Preparado')
        self.page.click('#viewSwitch [data-view="preview"]')
        expect(self.page.locator('#preview .ref')).to_contain_text('Salmos 23:1')
        for selector in ('#cProject', '#cPrev', '#cNext', '#projStatus', '#btnProj'):
            box = self.page.locator(selector).bounding_box()
            self.assertGreaterEqual(box['x'], 0, selector)
            self.assertLessEqual(box['x'] + box['width'], 391, selector)
        self.assertFalse(self.page.evaluate('document.documentElement.scrollWidth > innerWidth'))


class TabsTest(DesignCase):
    def test_every_tab_opens_and_keyboard_reaches_the_controls(self):
        for tab in ('biblia', 'harpa', 'louvores', 'internet', 'departamentos', 'parede', 'config'):
            with self.subTest(tab=tab):
                self.page.click(f'#tabs [data-tab="{tab}"]')
                expect(self.page.locator(f'#pane-{tab}')).to_be_visible()
                expect(self.page.locator(f'#tabs [data-tab="{tab}"]')).to_have_attribute('aria-current', 'page')
                self.assertFalse(self.page.evaluate('document.documentElement.scrollWidth > innerWidth'))
        self.assertEqual(self.page.evaluate('__sr.gum'), 0)
        self.page.click('#tabs [data-tab="biblia"]')
        self.page.focus('#tabs [data-tab="biblia"]')
        seen = set()
        for _ in range(40):
            self.page.keyboard.press('Tab')
            seen.add(self.page.evaluate('document.activeElement.id || document.activeElement.className'))
        for wanted in ('bRef', 'btnVoice', 'bTitle', 'bVerBtn', 'cProject', 'btnProj'):
            self.assertIn(wanted, seen)
        # Ícones sem texto têm nome acessível.
        for selector in ('#cPrev', '#cNext', '#cClear', '#cBlack', '#btnMore', '#roteiroAdd', '#expandPreview', '#bChapPrev', '#bChapNext', '#btnVoice'):
            self.assertTrue(self.page.locator(selector).get_attribute('aria-label'), selector)

    def test_voice_panel_replaces_the_bottom_cards_and_closes_again(self):
        self.page.click('#btnVoice')
        expect(self.page.locator('#voicePanel')).to_be_visible()
        expect(self.page.locator('.bottom-cards')).to_be_hidden()
        self.page.click('#vCollapse')
        expect(self.page.locator('.bottom-cards')).to_be_visible()

    def test_lite_mode_turns_blur_off(self):
        self.page.click('#tabs [data-tab="config"]')
        self.page.check('#cLite')
        self.assertEqual(self.page.evaluate("getComputedStyle(document.querySelector('#side')).backdropFilter"), 'none')
        self.page.reload()
        expect(self.page.locator('#projStatus')).to_contain_text('conectada')
        self.assertTrue(self.page.evaluate("document.body.classList.contains('lite')"))


if __name__ == '__main__':
    unittest.main()
