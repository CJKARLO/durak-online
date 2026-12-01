import random
import uuid


SUITS = ('♠', '♥', '♦', '♣')
RANKS = ('6', '7', '8', '9', '10', 'J', 'Q', 'K', 'A')
RANK_VALUE = {rank: value for value, rank in enumerate(RANKS)}
DIFFICULTIES = ('normal', 'positive', 'high', 'extreme')
DIFFICULTY_NAMES = {
    'normal': 'Normal',
    'positive': 'Positive',
    'high': 'High',
    'extreme': 'Extreme',
}


def new_player(name, is_bot=False, difficulty='normal'):
    return {
        'id': uuid.uuid4().hex,
        'name': name,
        'is_bot': is_bot,
        'difficulty': difficulty,
        'hand': [],
    }


def create_game(room_code, capacity, host, difficulty=None, bot_count=0):
    players = [host]
    players.extend(
        new_player(f'Durak bot {index + 1}', True, difficulty or 'normal')
        for index in range(bot_count)
    )
    return {
        'game_type': 'durak',
        'code': room_code,
        'capacity': capacity,
        'host_id': host['id'],
        'players': players,
        'started': False,
        'finished': False,
        'winner_id': None,
        'deck': [],
        'discard': [],
        'table': [],
        'trump_suit': None,
        'trump_card': None,
        'attacker': None,
        'defender': None,
        'defender_limit': 0,
        'message': 'O‘yinchilar xonaga qo‘shilishini kutyapmiz.',
        'difficulty': difficulty,
    }


def start_game(state):
    if len(state['players']) < 2:
        raise ValueError('O‘yin boshlash uchun kamida 2 o‘yinchi kerak.')
    deck = [
        {'id': f'{suit}{rank}', 'suit': suit, 'rank': rank}
        for suit in SUITS for rank in RANKS
    ]
    random.SystemRandom().shuffle(deck)
    state['trump_card'] = deck[0]
    state['trump_suit'] = deck[0]['suit']
    state['deck'] = deck
    state['discard'] = []
    state['table'] = []
    state['finished'] = False
    state['winner_id'] = None
    for player in state['players']:
        player['hand'] = []
    for _ in range(6):
        for player in state['players']:
            player['hand'].append(state['deck'].pop())
    trumps = [(index, card) for index, player in enumerate(state['players']) for card in player['hand'] if card['suit'] == state['trump_suit']]
    attacker = min(trumps, key=lambda item: RANK_VALUE[item[1]['rank']])[0] if trumps else random.randrange(len(state['players']))
    state['attacker'] = attacker
    state['defender'] = next_active(state, attacker)
    state['defender_limit'] = len(state['players'][state['defender']]['hand'])
    state['manual_drawing'] = False
    state.pop('draw_index', None)
    state.pop('draw_target', None)
    state['started'] = True
    state['message'] = f"{state['players'][attacker]['name']} hujum qiladi."


def draw_card(state, player_index):
    if not state.get('manual_drawing'):
        raise ValueError('Hozir karta olish vaqt emas.')
    if player_index != state.get('draw_index'):
        raise ValueError('Hozir karta oladigan o‘yinchi navbatda emas.')
    if not state['deck']:
        raise ValueError('Koloda tugadi.')
    player = state['players'][player_index]
    player['hand'].append(state['deck'].pop())
    state['message'] = f"{player['name']} bitta karta oldi."
    target = state.get('draw_target', 6)
    count = len(state['players'])
    if len(player['hand']) >= target:
        state['draw_index'] = (player_index + 1) % count
    for _ in range(count):
        index = state['draw_index']
        if len(state['players'][index]['hand']) < target and state['deck']:
            break
        state['draw_index'] = (index + 1) % count
    if not state['deck'] or all(len(item['hand']) >= target for item in state['players']):
        _finish_manual_drawing(state)


def _finish_manual_drawing(state):
    state['manual_drawing'] = False
    state.pop('draw_index', None)
    state.pop('draw_target', None)

    alive = [index for index, player in enumerate(state['players']) if player['hand']]
    if len(alive) <= 1:
        state['finished'] = True
        state['winner_id'] = (
            next(player['id'] for index, player in enumerate(state['players']) if index != alive[0])
            if alive
            else None
        )
        if state['winner_id']:
            winner = next(player for player in state['players'] if player['id'] == state['winner_id'])
            state['message'] = f"{winner['name']} g‘olib!"
        else:
            state['message'] = 'O‘yin durangsiz tugadi.'
        return

    if state.get('game_type') == 'durak':
        trumps = [
            (index, card) for index, player in enumerate(state['players'])
            if player['hand']
            for card in player['hand'] if card['suit'] == state['trump_suit']
        ]
        attacker = min(trumps, key=lambda item: RANK_VALUE[item[1]['rank']])[0] if trumps else alive[0]
        state['attacker'] = attacker
        state['defender'] = next_active(state, attacker)
        state['defender_limit'] = len(state['players'][state['defender']]['hand'])
        state['message'] = f"{state['players'][attacker]['name']} hujum qiladi."
    else:
        leader = alive[0]
        begin_trick(state, leader)
        state['message'] = f"{state['players'][leader]['name']} yurishni boshlaydi."


def next_active(state, current):
    count = len(state['players'])
    for offset in range(1, count + 1):
        index = (current + offset) % count
        if state['players'][index]['hand'] or state['deck']:
            return index
    return current


def active_attack_cards(state):
    return [card for pair in state['table'] for card in (pair['attack'], pair['defend']) if card]


def can_attack(state, player_index, card):
    if not state['started'] or state['finished'] or player_index == state['defender']:
        return False
    player = state['players'][player_index]
    if card not in player['hand'] or len(state['table']) >= state['defender_limit']:
        return False
    if state['table'] and any(pair['defend'] is None for pair in state['table']):
        return False
    if not state['table']:
        return player_index == state['attacker']
    ranks_on_table = {item['rank'] for item in active_attack_cards(state)}
    return card['rank'] in ranks_on_table


def attack(state, player_index, card_id):
    player = state['players'][player_index]
    card = find_card(player['hand'], card_id)
    if not can_attack(state, player_index, card):
        raise ValueError('Bu kart bilan hozir hujum qilib bo‘lmaydi.')
    player['hand'].remove(card)
    state['table'].append({'attack': card, 'defend': None})
    state['message'] = f"{player['name']} hujumga {card['rank']}{card['suit']} tashladi."


def defend(state, player_index, card_id, attack_index):
    if player_index != state['defender']:
        raise ValueError('Himoyani faqat hujum nishonidagi o‘yinchi qiladi.')
    if not 0 <= attack_index < len(state['table']):
        raise ValueError('Hujum kartasi topilmadi.')
    pair = state['table'][attack_index]
    if pair['defend'] is not None:
        raise ValueError('Bu hujum kartasi allaqachon yopilgan.')
    player = state['players'][player_index]
    card = find_card(player['hand'], card_id)
    if not beats(card, pair['attack'], state['trump_suit']):
        raise ValueError('Bu karta hujum kartasini yopolmaydi.')
    player['hand'].remove(card)
    pair['defend'] = card
    state['message'] = f"{player['name']} hujumni yopdi."


def beats(card, attack_card, trump_suit):
    if card['suit'] == attack_card['suit']:
        return RANK_VALUE[card['rank']] > RANK_VALUE[attack_card['rank']]
    return card['suit'] == trump_suit and attack_card['suit'] != trump_suit


def take_cards(state, player_index):
    if player_index != state['defender']:
        raise ValueError('Kartalarni faqat himoyachi olishi mumkin.')
    if not state['table'] or all(pair['defend'] for pair in state['table']):
        raise ValueError('Ochiq hujum bo‘lmaganda kartalarni olib bo‘lmaydi.')
    player = state['players'][player_index]
    for pair in state['table']:
        player['hand'].append(pair['attack'])
        if pair['defend']:
            player['hand'].append(pair['defend'])
    state['table'] = []
    finish_round(state, defender_took=True)


def finish_attack(state, player_index):
    if player_index != state['attacker']:
        raise ValueError('Hujumni faqat hujumchi yakunlay oladi.')
    if not state['table'] or any(pair['defend'] is None for pair in state['table']):
        raise ValueError('Avval barcha hujum kartalari yopilishi kerak.')
    for pair in state['table']:
        state['discard'].append(pair['attack'])
        state['discard'].append(pair['defend'])
    state['table'] = []
    finish_round(state, defender_took=False)


def finish_round(state, defender_took):
    old_defender = state['defender']
    first_drawer = next_active(state, old_defender) if defender_took else state['attacker']
    if not defender_took:
        first_drawer = state['attacker']
    alive = [index for index, player in enumerate(state['players']) if player['hand'] or state['deck']]
    if len(alive) <= 1:
        state['finished'] = True
        loser = state['players'][alive[0]] if alive else None
        state['winner_id'] = next(
            (player['id'] for player in state['players'] if loser is None or player['id'] != loser['id']),
            None,
        )
        if state['winner_id'] is None:
            state['message'] = 'O‘yin durangsiz tugadi.'
        else:
            winner = next(player for player in state['players'] if player['id'] == state['winner_id'])
            state['message'] = f"{winner['name']} g‘olib! Oxirgi qolgan — durak."
        return
    if state['deck']:
        state['manual_drawing'] = True
        state['draw_index'] = first_drawer
        state['draw_target'] = 6
        state['message'] = f"{state['players'][first_drawer]['name']} kolodadan karta oladi."
        return
    if defender_took:
        attacker = next_active(state, old_defender)
    else:
        if state['players'][old_defender]['hand']:
            attacker = old_defender
        else:
            attacker = next_active(state, old_defender)
    state['attacker'] = attacker
    state['defender'] = next_active(state, attacker)
    state['defender_limit'] = len(state['players'][state['defender']]['hand'])
    state['message'] = f"{state['players'][attacker]['name']} hujum qiladi."


def find_card(hand, card_id):
    for card in hand:
        if card['id'] == card_id:
            return card
    raise ValueError('Ushbu karta qo‘lingizda yo‘q.')


def bot_step(state):
    if not state['started'] or state['finished']:
        return False
    if state.get('manual_drawing'):
        draw_index = state.get('draw_index')
        if draw_index is not None and state['players'][draw_index]['is_bot']:
            draw_card(state, draw_index)
            return True
        return False
    attacker = state['players'][state['attacker']]
    defender = state['players'][state['defender']]
    if not state['table'] and attacker['is_bot']:
        card = choose_attack(state, attacker)
        attack(state, state['attacker'], card['id'])
        return True
    if state['table'] and any(pair['defend'] is None for pair in state['table']) and defender['is_bot']:
        pair_index, card = choose_defense(state, defender)
        if card:
            defend(state, state['defender'], card['id'], pair_index)
        else:
            take_cards(state, state['defender'])
        return True
    if state['table'] and all(pair['defend'] for pair in state['table']) and attacker['is_bot']:
        card = choose_extra_attack(state, attacker)
        if card:
            attack(state, state['attacker'], card['id'])
        else:
            finish_attack(state, state['attacker'])
        return True
    return False


def choose_attack(state, player):
    cards = player['hand']
    level = player['difficulty']
    if level == 'normal':
        return random.choice(cards)
    return min(cards, key=lambda card: card_cost(card, state['trump_suit'], level))


def choose_extra_attack(state, player):
    candidates = [
        card for card in player['hand']
        if can_attack(state, state['attacker'], card)
    ]
    if not candidates:
        return None
    level = player['difficulty']
    if level == 'normal' and random.random() < 0.55:
        return None
    if level == 'positive' and random.random() < 0.3:
        return None
    if level == 'high' and random.random() < 0.12:
        return None
    return min(candidates, key=lambda card: card_cost(card, state['trump_suit'], level))


def choose_defense(state, player):
    level = player['difficulty']
    options = []
    for index, pair in enumerate(state['table']):
        if pair['defend'] is not None:
            continue
        for card in player['hand']:
            if beats(card, pair['attack'], state['trump_suit']):
                options.append((index, card))
    if not options:
        return None, None
    if level == 'normal':
        return random.choice(options)
    best = min(
        options,
        key=lambda item: defense_cost(item[1], state['trump_suit'], level),
    )
    trump_options = [item for item in options if item[1]['suit'] == state['trump_suit']]
    low_nontrump_attack = all(
        pair['attack']['suit'] != state['trump_suit']
        and RANK_VALUE[pair['attack']['rank']] <= 2
        for pair in state['table'] if pair['defend'] is None
    )
    if (
        level == 'high'
        and len(trump_options) == len(options)
        and low_nontrump_attack
        and len(player['hand']) >= 5
    ):
        return None, None
    if (
        level == 'extreme'
        and len(trump_options) == len(options)
        and len(player['hand']) >= 4
        and len(state['deck']) > 8
        and all(RANK_VALUE[item[1]['rank']] < RANK_VALUE['Q'] for item in trump_options)
        and low_nontrump_attack
    ):
        return None, None
    return best


def card_cost(card, trump_suit, level):
    value = RANK_VALUE[card['rank']]
    trump_cost = 12 if card['suit'] == trump_suit else 0
    if level == 'positive':
        return value + trump_cost
    if level == 'high':
        return value * 1.5 + trump_cost * 2
    if level == 'extreme':
        return value * 2 + trump_cost * 3
    return value


def defense_cost(card, trump_suit, level):
    value = RANK_VALUE[card['rank']]
    if level == 'positive':
        return value + (12 if card['suit'] == trump_suit else 0)
    if level == 'high':
        return value * 1.5 + (24 if card['suit'] == trump_suit else 0)
    return value * 2 + (36 if card['suit'] == trump_suit else 0)