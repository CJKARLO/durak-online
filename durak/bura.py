import random

from .game import SUITS, new_player


BURA_RANKS = ('6', '7', '8', '9', '10', 'J', 'Q', 'K', 'A')
BURA_POWER = {
    '6': 1,
    '7': 2,
    '8': 3,
    '9': 4,
    'J': 5,
    'Q': 6,
    'K': 7,
    '10': 8,
    'A': 9,
}
CARD_POINTS = {'A': 11, '10': 10, 'K': 4, 'Q': 3, 'J': 2}


def create_game(room_code, capacity, host, bot_count=0, difficulty='normal'):
    if capacity not in (2, 3, 4):
        raise ValueError('Bura 2, 3 yoki 4 o‘yinchi bilan o‘ynaladi.')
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
        'rubber_scores': [0] * len(players),
        'message': 'O‘yinchilar xonaga qo‘shilishini kutyapmiz.',
        'difficulty': difficulty,
    }


def _make_card(suit, rank):
    return {
        'id': f'{suit}{rank}',
        'suit': suit,
        'rank': rank,
        'power': BURA_POWER[rank],
        'points': CARD_POINTS.get(rank, 0),
    }


def start_game(state):
    if len(state['players']) < 2:
        raise ValueError('O‘yin boshlash uchun kamida 2 o‘yinchi kerak.')
    if len(state['players']) > 4:
        raise ValueError('Bura ko‘pi bilan 4 o‘yinchi bilan o‘ynaladi.')

    deck = [_make_card(suit, rank) for suit in SUITS for rank in BURA_RANKS]
    random.SystemRandom().shuffle(deck)
    state['trump_card'] = deck.pop()
    state['trump_suit'] = state['trump_card']['suit']
    state['deck'] = deck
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
    state['defender'] = None
    state['manual_drawing'] = False
    state.pop('draw_index', None)
    state.pop('draw_target', None)
    state['started'] = True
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


def beats(card, lead_card, trump_suit):
    card_power = card.get('power', BURA_POWER[card['rank']])
    lead_power = lead_card.get('power', BURA_POWER[lead_card['rank']])
    if card['suit'] == lead_card['suit']:
        return card_power > lead_power
    return card['suit'] == trump_suit and lead_card['suit'] != trump_suit


def canBeatCards(lead_cards, response_cards, trump_suit):
    if not lead_cards or len(lead_cards) != len(response_cards):
        return False
    return all(beats(response, lead, trump_suit) for lead, response in zip(lead_cards, response_cards))


def checkCombination(state, player_index):
    hand = state['players'][player_index]['hand']
    trump_suit = state['trump_suit']
    trump_cards = [card for card in hand if card['suit'] == trump_suit]
    aces = [card for card in hand if card['rank'] == 'A']

    suits = {card['suit'] for card in hand}
    molodka = None
    for suit in suits:
        if suit != trump_suit and sum(card['suit'] == suit for card in hand) == 3:
            molodka = suit
            break

    return {
        'bura': len(trump_cards) >= 3,
        'molodka': molodka,
        'four_aces': len(aces) >= 4,
    }


def calculateWinner(state):
    scores = state['scores']
    qualified = [index for index, score in enumerate(scores) if score >= 61]
    if len(qualified) == 1:
        return qualified[0]

    highest = max(scores)
    leaders = [index for index, score in enumerate(scores) if score == highest]
    if len(leaders) == 1:
        return leaders[0] if scores[leaders[0]] >= 61 else None
    if all(score == 60 for score in scores):
        return None
    return None


def play(state, player_index, card_ids):
    if not state['started'] or state['finished']:
        raise ValueError('O‘yin hozir yurish uchun tayyor emas.')
    if player_index != state['turn_index']:
        raise ValueError('Hozir sizning navbatingiz emas.')
    if not isinstance(card_ids, list) or not 1 <= len(card_ids) <= 3:
        raise ValueError('Bir yurishda 1, 2 yoki 3 ta karta tashlang.')
    if len(set(card_ids)) != len(card_ids):
        raise ValueError('Bir kartani ikki marta tashlab bo‘lmaydi.')

    player = state['players'][player_index]
    cards = [_find_card(player['hand'], card_id) for card_id in card_ids]
    for card in cards:
        card.setdefault('power', BURA_POWER[card['rank']])
        card['points'] = card['points'] if 'points' in card else CARD_POINTS.get(card['rank'], 0)

    if state['table']:
        lead_count = len(state['table'][0]['cards'])
        if len(cards) != lead_count:
            raise ValueError('Tashlangan kartalar soniga teng miqdorda karta tashlang.')
    else:
        lead_suits = {card['suit'] for card in cards}
        if len(cards) in (2, 3) and len(lead_suits) != 1:
            raise ValueError('2 yoki 3 ta kartani bir xil mastdan tashlang.')

    for card in cards:
        player['hand'].remove(card)

    face_down = False
    if state['table']:
        lead_cards = state['table'][0]['cards']
        face_down = not canBeatCards(lead_cards, cards, state['trump_suit'])

    state['table'].append({
        'cards': cards,
        'player_index': player_index,
        'face_down': face_down,
    })
    state['message'] = f"{player['name']} {len(cards)} ta karta tashladi."

    if state['table'] and face_down:
        _finish_trick(state)
    elif len(state['table']) == len(state['trick_order']):
        _finish_trick(state)
    else:
        position = len(state['table'])
        state['turn_index'] = state['trick_order'][position]


def declare_bura(state, player_index):
    if not state['started'] or state['finished']:
        raise ValueError('O‘yin hozir yurish uchun tayyor emas.')
    if player_index != state['turn_index']:
        raise ValueError('Bura faqat yurish navbatida e’lon qilinadi.')

    combination = checkCombination(state, player_index)
    if not combination['bura']:
        raise ValueError('Bura uchun qo‘lda 3 ta kozir kerak.')

    state['finished'] = True
    state['winner_id'] = state['players'][player_index]['id']
    state['rubber_scores'][player_index] += 3
    state['message'] = f"{state['players'][player_index]['name']} Bura e’lon qildi va darhol g‘olib bo‘ldi!"


def declare_molodka(state, player_index, card_ids):
    if not state['started'] or state['finished']:
        raise ValueError('O‘yin hozir yurish uchun tayyor emas.')
    if player_index != state['turn_index']:
        raise ValueError('Molodka faqat yurish navbatida e’lon qilinadi.')
    if state['table']:
        raise ValueError('Molodkani faqat yangi yurishni boshlashda e’lon qilish mumkin.')

    combination = checkCombination(state, player_index)
    if not combination['molodka']:
        raise ValueError('Molodka uchun qo‘lda 3 ta bir xil oddiy mast kerak.')
    if not isinstance(card_ids, list) or len(card_ids) != 3:
        raise ValueError('Molodka uchun aynan 3 ta karta tanlang.')

    cards = [_find_card(state['players'][player_index]['hand'], card_id) for card_id in card_ids]
    if {card['suit'] for card in cards} != {combination['molodka']}:
        raise ValueError('Molodka uchun bir xil oddiy mastning 3 ta kartasi kerak.')

    play(state, player_index, card_ids)
    state['message'] = f"{state['players'][player_index]['name']} Molodka e’lon qildi!"


def _finish_trick(state):
    if not state['table']:
        return

    lead_play = state['table'][0]
    lead_cards = lead_play['cards']
    winner_index = lead_play['player_index']

    for response in state['table'][1:]:
        if not canBeatCards(lead_cards, response['cards'], state['trump_suit']):
            winner_index = lead_play['player_index']
            break
        winner_index = response['player_index']

    points = sum(
        card['points']
        for play_item in state['table']
        for card in play_item['cards']
    )
    state['scores'][winner_index] += points
    state['discard'].extend(
        card
        for play_item in state['table']
        for card in play_item['cards']
    )
    state['last_trick'] = list(state['table'])
    state['table'] = []

    no_cards_left = not state['deck'] and all(not player['hand'] for player in state['players'])
    if no_cards_left:
        winner = calculateWinner(state)
        if winner is None:
            state['finished'] = True
            state['winner_id'] = None
            state['message'] = 'O‘yin durang bilan tugadi.'
        else:
            _finish_party(state, winner)
        return

    if state['deck']:
        state['manual_drawing'] = True
        state['draw_index'] = winner_index
        state['draw_target'] = 3
        state['turn_index'] = None
        state['message'] = f"{state['players'][winner_index]['name']} qo‘lni oldi va kolodadan birinchi karta oladi."
        return

    begin_trick(state, winner_index)
    state['message'] = f"{state['players'][winner_index]['name']} yuradi."


def _finish_party(state, winner_index):
    loser_scores = [
        score for index, score in enumerate(state['scores'])
        if index != winner_index
    ]
    if loser_scores:
        loser_score = max(loser_scores)
        if loser_score == 0:
            party_points = 3
        elif loser_score < 31:
            party_points = 2
        else:
            party_points = 1
    else:
        party_points = 1

    state['finished'] = True
    state['winner_id'] = state['players'][winner_index]['id']
    state['rubber_scores'][winner_index] += party_points
    state['message'] = f"{state['players'][winner_index]['name']} {state['scores'][winner_index]} ochko bilan g‘olib (+{party_points} reyting)!"


def draw_card(state, player_index):
    if not state.get('manual_drawing'):
        raise ValueError('Hozir karta olish navbati emas.')
    if player_index != state.get('draw_index'):
        raise ValueError('Hozir karta oladigan o‘yinchi navbatda emas.')
    if not state['deck']:
        raise ValueError('Koloda tugadi.')

    player = state['players'][player_index]
    player['hand'].append(state['deck'].pop())
    state['message'] = f"{player['name']} kolodadan karta oldi."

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

    player_index = state['turn_index']
    player = state['players'][player_index]
    if not player['is_bot']:
        return False

    if checkCombination(state, player_index)['bura']:
        declare_bura(state, player_index)
        return True

    if not state['table']:
        max_count = min(3, len(player['hand']))
        if max_count >= 3:
            suit_groups = {}
            for card in player['hand']:
                suit_groups.setdefault(card['suit'], []).append(card)
            groups = [cards for cards in suit_groups.values() if len(cards) >= 3]
            if groups:
                largest = max(groups, key=len)
                count = random.randint(1, min(3, len(largest)))
                cards = sorted(largest, key=_card_cost)[:count]
            else:
                cards = sorted(player['hand'], key=_card_cost)[:1]
        else:
            cards = sorted(player['hand'], key=_card_cost)[:random.randint(1, max_count)]
        play(state, player_index, [card['id'] for card in cards])
        return True

    lead_count = len(state['table'][0]['cards'])
    lead_cards = state['table'][0]['cards']
    candidates = [
        card for card in player['hand']
        if beats(card, lead_cards[0], state['trump_suit'])
    ]

    if len(cards_for_count(player['hand'], lead_count)) == lead_count:
        selected = cards_for_count(player['hand'], lead_count)
        if canBeatCards(lead_cards, selected, state['trump_suit']):
            play(state, player_index, [card['id'] for card in selected])
            return True

    if len(player['hand']) >= lead_count:
        losing = sorted(player['hand'], key=_card_cost)[:lead_count]
        play(state, player_index, [card['id'] for card in losing])
        return True

    return False


def cards_for_count(hand, count):
    if len(hand) < count:
        return []
    return sorted(hand, key=_card_cost)[:count]


def _choose_cards(state, player, count):
    cards = list(player['hand'])
    if state['table']:
        lead_cards = state['table'][0]['cards']
        for response_count in (count,):
            if len(cards) >= response_count:
                selected = sorted(cards, key=_card_cost)[:response_count]
                if canBeatCards(lead_cards, selected, state['trump_suit']):
                    return selected
    return sorted(cards, key=_card_cost)[:count]


def _card_cost(card):
    return (
        card.get('points', CARD_POINTS.get(card['rank'], 0)),
        card.get('power', BURA_POWER[card['rank']]),
    )


def _find_card(hand, card_id):
    for card in hand:
        if card['id'] == card_id:
            return card
    raise ValueError('Ushbu karta qo‘lingizda yo‘q.')


def _strength(card, lead_suit, trump_suit):
    power = card.get('power', BURA_POWER[card['rank']])
    if card['suit'] == trump_suit:
        return (2, power)
    if card['suit'] == lead_suit:
        return (1, power)
    return (0, power)