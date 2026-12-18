"""Gerador de frases faladas para medir o interpretador de referências bíblicas (js/voice-nlu.js).

Tudo é produzido de forma determinística (semente fixa): números por extenso, os 66 livros com
variações de nome, as muletas e hesitações do pregador, erros típicos do reconhecedor e conversas
sem referência. O texto é o que o reconhecedor entregaria, sem áudio.
"""
import random

UNITS = ['zero', 'um', 'dois', 'três', 'quatro', 'cinco', 'seis', 'sete', 'oito', 'nove', 'dez', 'onze', 'doze', 'treze',
         'quatorze', 'quinze', 'dezesseis', 'dezessete', 'dezoito', 'dezenove']
TENS = ['', '', 'vinte', 'trinta', 'quarenta', 'cinquenta', 'sessenta', 'setenta', 'oitenta', 'noventa']
HUNDREDS = ['', 'cento', 'duzentos', 'trezentos', 'quatrocentos', 'quinhentos', 'seiscentos', 'setecentos', 'oitocentos', 'novecentos']


def words(n):
    if n < 20:
        return UNITS[n]
    if n < 100:
        t, u = divmod(n, 10)
        return TENS[t] + (f' e {UNITS[u]}' if u else '')
    if n == 100:
        return 'cem'
    h, rest = divmod(n, 100)
    return HUNDREDS[h] + (f' e {words(rest)}' if rest else '')


# (nome canônico, capítulos, [nomes falados])
BOOKS = [
    ('Gênesis', 50, ['Gênesis']), ('Êxodo', 40, ['Êxodo']), ('Levítico', 27, ['Levítico']), ('Números', 36, ['Números']),
    ('Deuteronômio', 34, ['Deuteronômio']), ('Josué', 24, ['Josué']), ('Juízes', 21, ['Juízes']), ('Rute', 4, ['Rute']),
    ('1 Samuel', 31, ['Primeiro Samuel', 'Primeira de Samuel', '1 Samuel']), ('2 Samuel', 24, ['Segundo Samuel', 'Segunda de Samuel', '2 Samuel']),
    ('1 Reis', 22, ['Primeiro Reis', 'Primeiro livro de Reis', '1 Reis']), ('2 Reis', 25, ['Segundo Reis', 'Segundo livro de Reis', '2 Reis']),
    ('1 Crônicas', 29, ['Primeiro Crônicas', 'Primeira Crônicas', '1 Crônicas']), ('2 Crônicas', 36, ['Segundo Crônicas', 'Segunda Crônicas', '2 Crônicas']),
    ('Esdras', 10, ['Esdras']), ('Neemias', 13, ['Neemias']), ('Ester', 10, ['Ester']), ('Jó', 42, ['Jó']),
    ('Salmos', 150, ['Salmo', 'Salmos']), ('Provérbios', 31, ['Provérbios']), ('Eclesiastes', 12, ['Eclesiastes']),
    ('Cantares', 8, ['Cantares', 'Cantares de Salomão', 'Cântico dos Cânticos']), ('Isaías', 66, ['Isaías']), ('Jeremias', 52, ['Jeremias']),
    ('Lamentações', 5, ['Lamentações']), ('Ezequiel', 48, ['Ezequiel']), ('Daniel', 12, ['Daniel']), ('Oseias', 14, ['Oseias']),
    ('Joel', 3, ['Joel']), ('Amós', 9, ['Amós']), ('Obadias', 1, ['Obadias']), ('Jonas', 4, ['Jonas']), ('Miqueias', 7, ['Miqueias']),
    ('Naum', 3, ['Naum']), ('Habacuque', 3, ['Habacuque']), ('Sofonias', 3, ['Sofonias']), ('Ageu', 2, ['Ageu']),
    ('Zacarias', 14, ['Zacarias']), ('Malaquias', 4, ['Malaquias']), ('Mateus', 28, ['Mateus', 'Evangelho de Mateus', 'Evangelho segundo Mateus']),
    ('Marcos', 16, ['Marcos', 'Evangelho de Marcos']), ('Lucas', 24, ['Lucas', 'Evangelho de Lucas', 'Evangelho segundo Lucas']),
    ('João', 21, ['João', 'Evangelho de João', 'Evangelho segundo João']), ('Atos', 28, ['Atos', 'Atos dos Apóstolos']),
    ('Romanos', 16, ['Romanos', 'Carta aos Romanos']), ('1 Coríntios', 16, ['Primeira Coríntios', 'Primeira carta aos Coríntios', '1 Coríntios']),
    ('2 Coríntios', 13, ['Segunda Coríntios', 'Segunda carta aos Coríntios', '2 Coríntios']), ('Gálatas', 6, ['Gálatas']),
    ('Efésios', 6, ['Efésios']), ('Filipenses', 4, ['Filipenses']), ('Colossenses', 4, ['Colossenses']),
    ('1 Tessalonicenses', 5, ['Primeira Tessalonicenses', 'Primeira carta aos Tessalonicenses']),
    ('2 Tessalonicenses', 3, ['Segunda Tessalonicenses', 'Segunda carta aos Tessalonicenses']),
    ('1 Timóteo', 6, ['Primeiro Timóteo', 'Primeira carta a Timóteo']), ('2 Timóteo', 4, ['Segundo Timóteo', 'Segunda carta a Timóteo']),
    ('Tito', 3, ['Tito']), ('Filemom', 1, ['Filemom']), ('Hebreus', 13, ['Hebreus', 'Carta aos Hebreus']), ('Tiago', 5, ['Tiago']),
    ('1 Pedro', 5, ['Primeiro Pedro', 'Primeira de Pedro', 'Primeira carta de Pedro']), ('2 Pedro', 3, ['Segundo Pedro', 'Segunda de Pedro']),
    ('1 João', 5, ['Primeira de João', 'Primeira carta de João', '1 João']), ('2 João', 1, ['Segunda de João', 'Segunda João']),
    ('3 João', 1, ['Terceira de João', 'Terceira João']), ('Judas', 1, ['Judas']), ('Apocalipse', 22, ['Apocalipse']),
]

# Como o reconhecedor às vezes escreve o nome.
MISHEARD = {'Lucas': ['Lukas', 'Luca'], 'Mateus': ['Mateu', 'Mateos'], 'Apocalipse': ['Apocalise', 'Apocalípsi'], 'Hebreus': ['Ebreus'],
            'Gênesis': ['Genesis', 'Genezis'], 'Provérbios': ['Proverbios'], 'Romanos': ['Romano'], 'Efésios': ['Efésio'],
            'Filipenses': ['Filipense'], 'Marcos': ['Marco']}
NUMBER_ERRORS = {'cinco': ('sinco', 5), 'quatro': ('quato', 4), 'dezesseis': ('dezasseis', 16), 'dezessete': ('dezassete', 17), 'dezenove': ('dezanove', 19)}

HESITATIONS = ['é', 'hum', 'ah', 'então', 'né']
LEADS = ['', '', 'Vamos abrir em', 'Vamos abrir no livro de', 'Abram comigo em', 'Irmãos, abram suas Bíblias em', 'Vamos ler em', 'Quem encontrou',
         'Agora vamos para', 'Peguem a Bíblia em', 'Quero que abram em']
# Livros em que o capítulo é único: "Judas 24" é capítulo 1, versículo 24.
LONE_ONLY = ('marcado', 'e-marcado', 'distante', 'de-numero', 'hesitacao', 'repeticao', 'intervalo')


def spoken(n, digits):
    return str(n) if digits else words(n)


def make_cases(seed=20260101, per_book=60):
    """Lista de (texto, esperado, categoria). esperado = (livro, capítulo, v1, v2)."""
    rng = random.Random(seed)
    cases = []
    for bi, (name, chapters, names) in enumerate(BOOKS):
        lone = chapters == 1
        made = 0
        while made < per_book:
            lead = rng.choice(LEADS)
            book = rng.choice(names)
            ch = 1 if lone else rng.randint(1, chapters)
            v1 = rng.randint(1, 30)
            v2 = v1 + rng.randint(1, 6)
            digits = rng.random() < 0.4
            c, v, w = spoken(ch, digits), spoken(v1, digits), spoken(v2, digits)
            # "vinte quatro" é lido como vinte e quatro: a ambiguidade é resolvida como número composto.
            round_ten = (not digits) and ch % 10 == 0 and v1 < 10
            kind = rng.randrange(13)
            ranged = False
            if kind == 0 and not lone and not round_ten:
                text, cat = f'{book} {c} {v}', 'solto'
            elif kind == 1:
                text, cat = f'{book} capítulo {c} versículo {v}', 'marcado'
            elif kind == 2 and not lone and not round_ten:
                text, cat = f'{book} {c} e {v}', 'e-solto'
            elif kind == 3:
                text, cat = f'{book} capítulo {c} e versículo {v}', 'e-marcado'
            elif kind == 4 and not lone:
                text, cat = f'{book} {c} verso {v}', 'verso'
            elif kind == 5:
                text, cat = f'{book}, capítulo de número {c}, versículo de número {v}', 'de-numero'
            elif kind == 6:
                text, cat = f'{book} capítulo {c}, acompanhe comigo o versículo {v}', 'distante'
            elif kind == 7 and not lone:
                text, cat = f'{book} {c}, a partir do verso {v}', 'a-partir'
            elif kind == 8:
                text, cat = f'{book}, {rng.choice(HESITATIONS)}, capítulo {c}, {rng.choice(HESITATIONS)}, versículo {v}', 'hesitacao'
            elif kind == 9:
                text, cat = f'{book} {book} capítulo {c} versículo {v}', 'repeticao'
            elif kind == 10:
                text, cat, ranged = f'{book} capítulo {c} versículo {v} ao {w}', 'intervalo', True
            elif kind == 11 and not lone:
                text, cat, ranged = f'{book} {c} do {v} ao {w}', 'intervalo-do', True
            elif kind == 12 and not lone and not round_ten:
                text, cat, ranged = f'{book} {c} {v} a {w}', 'intervalo-solto', True
            else:
                continue
            text = f'{lead} {text}'.strip() + rng.choice(['', '.'])
            cases.append((text, (bi, ch, v1, v2 if ranged else None), cat))
            made += 1
    for bi, (name, chapters, names) in enumerate(BOOKS):
        if chapters == 1:
            for n in (rng.randint(2, 20) for _ in range(6)):
                cases.append((f'{rng.choice(names)} {words(n)}', (bi, 1, n, None), 'capitulo-unico'))
                cases.append((f'{rng.choice(names)} versículo {n}', (bi, 1, n, None), 'capitulo-unico'))
    return cases


def chapter_cases(seed=7):
    rng = random.Random(seed)
    out = []
    for bi, (name, chapters, names) in enumerate(BOOKS):
        if chapters == 1:
            continue
        for _ in range(8):
            ch = rng.randint(1, chapters)
            out.append((f'{rng.choice(LEADS)} {rng.choice(names)} capítulo {words(ch)}'.strip(), (bi, ch, None, None), 'so-capitulo'))
    return out


def noisy_cases(seed=11):
    """Erros de transcrição: nome aproximado, número mal escrito. Precisam acertar; podem pedir confirmação."""
    rng = random.Random(seed)
    out = []
    index = {name: bi for bi, (name, _, _) in enumerate(BOOKS)}
    for name, variants in MISHEARD.items():
        bi = index[name]
        chapters = BOOKS[bi][1]
        for variant in variants:
            for _ in range(10):
                ch, v = rng.randint(1, chapters), rng.randint(1, 25)
                out.append((f'{variant} capítulo {words(ch)} versículo {words(v)}', (bi, ch, v, None), 'nome-aproximado'))
                out.append((f'{variant} {ch} {v}', (bi, ch, v, None), 'nome-aproximado'))
    for right, (wrong, n) in NUMBER_ERRORS.items():
        out.append((f'Lucas capítulo {wrong} versículo {words(3)}', (41, n, 3, None), 'numero-aproximado'))
        out.append((f'João 3 versículo {wrong}', (42, 3, n, None), 'numero-aproximado'))
    return out


# Falas em pedaços: cada item chega como um resultado final do reconhecedor.
FRAGMENTS = [
    (['Vamos abrir no livro de João', 'capítulo três', 'versículo dezesseis'], (42, 3, 16, None)),
    (['Vamos abrir em Lucas', 'capítulo cinco', 'versículo quatro'], (41, 5, 4, None)),
    (['Romanos', 'cinco', 'oito'], (44, 5, 8, None)),
    (['Hebreus capítulo quatro', 'versículo doze'], (57, 4, 12, None)),
    (['Abram em Filipenses', 'quatro', 'treze'], (49, 4, 13, None)),
]

NEGATIVES = [
    'Bom dia irmãos, que a paz do Senhor esteja com todos vocês', 'Hoje temos trinta e cinco pessoas na igreja',
    'O culto de domingo começa às dezoito horas', 'Vamos nos levantar para a oração', 'Marcos tem cinco filhos',
    'Lucas comprou duas cadeiras novas', 'O Mateus chegou atrasado hoje', 'João disse que vem às sete', 'Tiago trouxe quatro bolos',
    'Atos de bondade valem mais que palavras', 'Judas traiu o Senhor por trinta moedas de prata', 'Moisés subiu o monte e ficou quarenta dias',
    'Jesus alimentou cinco mil homens com cinco pães', 'Deus é fiel e nunca nos abandona', 'A oferta de hoje será para a reforma do telhado',
    'Pedro negou três vezes', 'Precisamos de dez voluntários para a limpeza', 'A reunião de jovens é na sexta às dezenove horas',
    'Amém irmãos, glória a Deus', 'Naquele tempo o povo estava em grande aflição', 'Quero agradecer a presença de cada um de vocês',
    'Estamos no quarto domingo do mês', 'Vamos orar pelos enfermos', 'O capítulo da novela acabou ontem', 'Esse versículo é muito conhecido',
    'Número do contato da secretaria é noventa e nove', 'Leiam em casa durante a semana', 'Abram o coração para receber a palavra',
    'Salmos e hinos e cânticos espirituais', 'A palavra de Deus é viva e eficaz', 'O livro de Provérbios é cheio de sabedoria',
    'Daniel ficou na cova dos leões', 'Jonas foi para Nínive depois de três dias', 'Isaías profetizou sobre o Messias',
    'Ester foi rainha', 'Tito veio ontem na reunião', 'Neemias reconstruiu o muro', 'Davi tinha oito irmãos',
    'Não abram em Lucas 12:6', 'nunca abra João 3:16', 'mil novecentos e noventa', 'Trezentos e quinze irmãos vieram do interior',
    'O versículo de ontem foi lindo', 'O capítulo anterior fala de amor', 'Paulo escreveu aos romanos quando estava preso',
    'Em Atos dos Apóstolos a igreja cresceu', 'Marcos e Lucas estavam juntos às oito da noite', 'Tiago, venha cá, são dez para as nove',
]


HYMN_TEMPLATES = [
    'Vamos cantar o hino {n} da Harpa Cristã', 'Abram suas harpas no número {n}', 'Vamos louvar com o hino de número {n}',
    'Harpa Cristã {n}', 'hino {n}', 'Cantemos o hino número {n}', 'Louvemos o {n} da harpa', 'vamos cantar o {n}',
    'Irmãos, abram na Harpa, hino {n}, vamos todos juntos', 'Agora o hino {n} da Harpa Cristã, em pé',
]


def hymn_cases(seed=5, total=640):
    """Os 640 hinos, cada um dito de formas diferentes (algarismos ou por extenso)."""
    rng = random.Random(seed)
    out = []
    for n in range(1, total + 1):
        for template in rng.sample(HYMN_TEMPLATES, 6):
            out.append((template.format(n=str(n) if rng.random() < 0.4 else words(n)), n))
    return out


# Roteiro de um culto: (fala, esperado). esperado = ('bible', bi, ch, v1) | ('harpa', n) | None (nada deve ser projetado).
SERVICE = [
    ('Bom dia irmãos, a paz do Senhor', None),
    ('Vamos cantar o hino 15 da Harpa Cristã', ('harpa', 15)),
    ('Agora em pé, vamos todos juntos', None),
    ('Vamos abrir em Lucas 12 versículo 4', ('bible', 41, 12, 4)),
    ('Marcos tem cinco filhos', None),
    ('Abram suas harpas no número 25', ('harpa', 25)),
    ('Agora vamos para João 3 e 16', ('bible', 42, 3, 16)),
    ('Vamos louvar com o hino de número 212', ('harpa', 212)),
    ('Temos quinze visitantes hoje', None),
    ('Salmo 23', ('bible', 18, 23, None)),
    ('Cantemos o 640', ('harpa', 640)),
    ('O culto de domingo começa às dezoito horas', None),
    ('Hino 641', ('harpa', 641)),
]
