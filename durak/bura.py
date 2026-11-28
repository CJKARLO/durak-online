import random

from .game import SUITS, new_player


BURA_RANKS = ('6', '7', '8', '9', 'J', 'Q', 'K', '10', 'A')
RANK_VALUE = {rank: value for value, rank in enumerate(BURA_RANKS)}
CARD_POINTS = {'A': 11, '10': 10, 'K': 4, 'Q': 3, 'J': 2}


def create_game(room_code, capacity, host, bot_count=0, difficulty='normal'):
    players = [host]
    players.extend(
        new_player(f'Bura bot {index + 1}', True, difficulty)
        for index in range(bot_count)
    )
    return {
        'game_type': 'bura',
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
        'last_trick': [],
        'trump_suit': None,
        'trump_card': None,
        'attacker': None,
        'defender': None,
        'defender_limit': 0,
        'turn_index': None,
        'trick_order': [],
        'scores': [0] * len(players),
        'message': 'O‘yinchilar xonaga qo‘shilishini kutyapmiz.',
        'difficulty': difficulty,
    }


def start_game(state):
    if len(state['players']) < 2:
        raise ValueError('O‘yin boshlash uchun kamida 2 o‘yinchi kerak.')
    deck = [
        {'id': f'{suit}{rank}', 'suit': suit, 'rank': rank}
        for suit in SUITS for rank in BURA_RANKS
    ]
    random.SystemRandom().shuffle(deck)
    state['trump_card'] = deck[0]
    state['trump_suit'] = deck[0]['suit']
    state['deck'] = deck[1:]
    state['discard'] = []
    state['table'] = []
    state['last_trick'] = []
    state['scores'] = [0] * len(state['players'])
    state['finished'] = False
    state['winner_id'] = None
    for player in state['players']:
        player['hand'] = [state['deck'].pop() for _ in range(3)]
    leader = random.randrange(len(state['players']))
    state['attacker'] = leader
    state['manual_drawing'] = False
    state.pop('draw_index', None)
    state.pop('draw_target', None)
    state['started'] = True
    state['message'] = f"{state['players'][leader]['name']} yurishni boshlaydi."
    begin_trick(state, leader)


def draw_card(state, player_index):
    if not state.get('manual_drawing'):
        raise ValueError('Hozir karta olish vaqt emas.')
    if player_index != state.get('draw_index'):
        raise ValueError('Hozir karta oladigan o‘yinchi navbatda emas.')
    if not state['deck']:
        raise ValueError('Koloda tugadi.')
    player = state['players'][player_index]
    player['hand'].append(state['deck'].pop())
    target = state.get('draw_target', 3)
    count = len(state['players'])
    if len(player['hand']) >= target:
        state['draw_index'] = (player_index + 1) % count
    for _ in range(count):
        index = state['draw_index']
        if len(state['players'][index]['hand']) < target and state['deck']:
            break
        state['draw_index'] = (index + 1) % count
    if not state['deck'] or all(len(item['hand']) >= target for item in state['players']):
        state['manual_drawing'] = False
        state.pop('draw_index', None)
        state.pop('draw_target', None)
        leader = state.get('attacker') or 0
        begin_trick(state, leader)
        state['message'] = f"{state['players'][leader]['name']} yurishni boshlaydi."


def begin_trick(state, leader):
    state['attacker'] = leader
    state['table'] = []
    state['trick_order'] = [
        (leader + offset) % len(state['players'])
        for offset in range(len(state['players']))
        if state['players'][(leader + offset) % len(state['players'])]['hand']
    ]
    state['turn_index'] = state['trick_order'][0] if state['trick_order'] else None


def play(state, player_index, card_ids):
    if not state['started'] or state['finished']:
        raise ValueError('O‘yin hozir yurish uchun tayyor emas.')
    if player_index != state['turn_index']:
        raise ValueError('Hozir sizning navbatingiz emas.')
    if not isinstance(card_ids, list) or not 1 <= len(card_ids) <= 3:
        raise ValueError('Bir yurishda 1, 2 yoki 3 ta karta tanlang.')
    if len(set(card_ids)) != len(card_ids):
        raise ValueError('Bir kartani ikki marta tanlab bo‘lmaydi.')
    if state['table'] and len(card_ids) > len(state['players'][player_index]['hand']):
        raise ValueError('Qo‘lingizda buncha karta qolmagan.')
    if not state['table'] and len(card_ids) > min(
        len(player['hand']) for player in state['players']
    ):
        raise ValueError('Raqibda buncha karta qolmagan.')
    if state['table'] and len(card_ids) != len(state['table'][0]['cards']):
        raise ValueError('Raqib tashlagan kartalar soniga teng miqdorda tashlang.')
    player = state['players'][player_index]
    cards = [_find_card(player['hand'], card_id) for card_id in card_ids]
    for card in cards:
        player['hand'].remove(card)
    face_down = False
    if state['table']:
        first_play = state['table'][0]
        lead_suit = first_play['cards'][0]['suit']
        first_strength = max(
            _strength(card, lead_suit, state['trump_suit'])
            for card in first_play['cards']
        )
        current_strength = max(
            _strength(card, lead_suit, state['trump_suit']) for card in cards
        )
        face_down = current_strength <= first_strength
    state['table'].append({
        'cards': cards,
        'player_index': player_index,
        'face_down': face_down,
    })
    state['message'] = f"{player['name']} {len(cards)} ta karta tashladi."
    if len(state['table']) == len(state['trick_order']):
        _finish_trick(state)
    else:
        state['turn_index'] = state['trick_order'][len(state['table'])]

def declare_bura(state, player_index):
    if not state['started'] or state['finished']:
        raise ValueError('O‘yin hozir yurish uchun tayyor emas.')
    if player_index != state['turn_index']:
        raise ValueError('Bura faqat navbatingizda e’lon qilinadi.')
    player = state['players'][player_index]
    if sum(card['suit'] == state['trump_suit'] for card in player['hand']) < 3:
        raise ValueError('Bura e’lon qilish uchun qo‘lingizda 3 ta ko‘rzki karta bo‘lishi kerak.')
    state['finished'] = True
    state['winner_id'] = player['id']
    state['message'] = f"{player['name']} Bura e’lon qildi va g‘olib bo‘ldi!"


def _finish_trick(state):
    lead_suit = state['table'][0]['cards'][0]['suit']

    def card_strength(item):
        return max(_strength(card, lead_suit, state['trump_suit']) for card in item['cards'])

    winning_play = max(state['table'], key=card_strength)
    winner_index = winning_play['player_index']
    points = sum(CARD_POINTS.get(card['rank'], 0) for item in state['table'] for card in item['cards'])
    state['scores'][winner_index] += points
    state['discard'].extend(card for item in state['table'] for card in item['cards'])
    state['last_trick'] = state['table']

    if state['scores'][winner_index] >= 31:
        state['finished'] = True
        state['winner_id'] = state['players'][winner_index]['id']
        state['message'] = f"{state['players'][winner_index]['name']} 31 ochkoga yetib, g‘olib bo‘ldi!"
        state['table'] = []
        return

    state['table'] = []
    if state['deck']:
        state['manual_drawing'] = True
        state['draw_index'] = winner_index
        state['draw_target'] = 3
        state['turn_index'] = None
        state['message'] = f"{state['players'][winner_index]['name']} kolodadan karta oladi."
        return

    if sum(bool(player['hand']) for player in state['players']) <= 1:
        high_score = max(state['scores'])
        winners = [index for index, score in enumerate(state['scores']) if score == high_score]
        if len(winners) == 1:
            state['winner_id'] = state['players'][winners[0]]['id']
            state['message'] = f"{state['players'][winners[0]]['name']} {high_score} ochko bilan g‘olib!"
        else:
            state['winner_id'] = None
            state['message'] = 'O‘yin durangsiz tugadi.'
        state['finished'] = True
        return

    begin_trick(state, winner_index)
    state['message'] = f"{state['players'][winner_index]['name']} yuradi. Hisobi: {state['scores'][winner_index]} ochko."


def bot_step(state):
    if not state['started'] or state['finished']:
        return False
    if state.get('manual_drawing'):
        draw_index = state.get('draw_index')
        if draw_index is not None and state['players'][draw_index]['is_bot']:
            draw_card(state, draw_index)
            return True
        return False
    if state['turn_index'] is None:
        return False
    player = state['players'][state['turn_index']]
    if not player['is_bot']:
        return False
    if sum(card['suit'] == state['trump_suit'] for card in player['hand']) >= 3:
        declare_bura(state, state['turn_index'])
        return True

    count = len(state['table'][0]['cards']) if state['table'] else random.randint(1, min(3, *(len(item['hand']) for item in state['players'])))
    cards = _choose_cards(state, player, count)
    play(state, state['turn_index'], [card['id'] for card in cards])
    return True


def _choose_cards(state, player, count):
    cards = list(player['hand'])
    if state['table']:
        lead_suit = state['table'][0]['cards'][0]['suit']
        best_strength = max(_strength(card, lead_suit, state['trump_suit']) for item in state['table'] for card in item['cards'])
        winning_cards = sorted((card for card in cards if _strength(card, lead_suit, state['trump_suit']) > best_strength), key=_card_cost)
        if len(winning_cards) >= count:
            return winning_cards[:count]
    cards.sort(key=_card_cost)
    non_trumps = [card for card in cards if card['suit'] != state['trump_suit']]
    chosen = (non_trumps or cards)[:count]
    if len(chosen) < count:
        chosen.extend(card for card in cards if card not in chosen)
        chosen = chosen[:count]
    return chosen


def _strength(card, lead_suit, trump_suit):
    if card['suit'] == trump_suit:
        return (2, RANK_VALUE[card['rank']])
    if card['suit'] == lead_suit:
        return (1, RANK_VALUE[card['rank']])
    return (0, RANK_VALUE[card['rank']])


def _card_cost(card):
    return (CARD_POINTS.get(card['rank'], 0), RANK_VALUE[card['rank']])


def _find_card(hand, card_id):
    for card in hand:
        if card['id'] == card_id:
            return card
    raise ValueError('Ushbu karta qo‘lingizda yo‘q.')