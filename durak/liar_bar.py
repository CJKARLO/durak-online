import random
import uuid


WAITING_FOR_PLAYERS = 'WAITING_FOR_PLAYERS'
ROUND_START = 'ROUND_START'
PLAYER_TURN = 'PLAYER_TURN'
RESOLVE_CHALLENGE = 'RESOLVE_CHALLENGE'
GAME_OVER = 'GAME_OVER'


class LiarsDeckEngine:
    def __init__(self, state=None):
        self.state = state or {}

    def create(self, room_code, capacity, host):
        players = [host]
        state = {
            'game_type': 'liars_deck',
            'code': room_code,
            'capacity': capacity,
            'host_id': host['id'],
            'players': players,
            'started': False,
            'finished': False,
            'winner_id': None,
            'phase': WAITING_FOR_PLAYERS,
            'turn_index': None,
            'last_play': None,
            'table_card': None,
            'message': 'O‘yinchilar xonaga qo‘shilishini kutyapmiz.',
            'chat': [],
        }
        self.state = state
        return state

    def add_bot(self, name, difficulty='normal'):
        self.state['players'].append({
            'id': uuid.uuid4().hex,
            'name': name,
            'is_bot': True,
            'difficulty': difficulty,
            'hand': [],
            'eliminated': False,
            'revolver': {'chambers': [False] * 6, 'current_shot': 0},
        })

    def start_round(self, state=None):
        state = state or self.state
        deck = ([{'id': uuid.uuid4().hex, 'rank': rank}
                 for rank in ('KING',) * 6 + ('QUEEN',) * 6 + ('ACE',) * 6]
                + [{'id': uuid.uuid4().hex, 'rank': 'JOKER'} for _ in range(2)])
        random.SystemRandom().shuffle(deck)
        alive = [p for p in state['players'] if not p.get('eliminated', False)]
        if len(alive) < 2:
            state['finished'] = True
            state['winner_id'] = alive[0]['id'] if alive else None
            state['phase'] = GAME_OVER
            return

        for player in alive:
            player['hand'] = [deck.pop() for _ in range(min(5, len(deck)))]
            if 'revolver' not in player:
                chambers = [False] * 6
                bullet_index = random.randrange(6)
                chambers[bullet_index] = True
                player['revolver'] = {'chambers': chambers, 'current_shot': 0}

        state['table_card'] = random.choice(('KING', 'QUEEN', 'ACE'))
        state['last_play'] = None
        state['phase'] = PLAYER_TURN
        first_alive = next(i for i, p in enumerate(state['players']) if p in alive)
        state['turn_index'] = first_alive
        state['started'] = True
        state['finished'] = False
        state['message'] = f"{state['players'][first_alive]['name']} kartani tashlaydi."

    def start_game(self, state=None):
        state = state or self.state
        alive_count = sum(not p.get('eliminated', False) for p in state['players'])
        if alive_count < 2:
            raise ValueError('O‘yin boshlash uchun kamida 2 tirik o‘yinchi kerak.')
        for player in state['players']:
            player.setdefault('eliminated', False)
            if 'revolver' not in player:
                chambers = [False] * 6
                chambers[random.randrange(6)] = True
                player['revolver'] = {'chambers': chambers, 'current_shot': 0}
        self.start_round(state)

    def play_cards(self, player_index, card_ids):
        state = self.state
        if state['phase'] != PLAYER_TURN:
            raise ValueError('Hozir karta tashlash holati emas.')
        if player_index != state['turn_index']:
            raise ValueError('Hozir sizning navbatingiz emas.')
        if not isinstance(card_ids, list) or not 1 <= len(card_ids) <= 3:
            raise ValueError('1 dan 3 tagacha karta tanlang.')
        if len(set(card_ids)) != len(card_ids):
            raise ValueError('Bir kartani ikki marta tanlab bo‘lmaydi.')

        player = state['players'][player_index]
        cards = []
        for card_id in card_ids:
            card = next((c for c in player['hand'] if c['id'] == card_id), None)
            if card is None:
                raise ValueError('Bunday karta qo‘lda yo‘q.')
            cards.append(card)
        for card in cards:
            player['hand'].remove(card)

        state['last_play'] = {
            'player_index': player_index,
            'cards': cards,
        }
        state['phase'] = PLAYER_TURN
        state['turn_index'] = self._next_alive(state, player_index)

        # Oxirgi qo'ldan karta qolgan o'yinchi majburiy chaqiruv rejimiga o'tadi.
        alive_with_cards = [i for i, p in enumerate(state['players'])
                            if not p.get('eliminated', False) and p['hand']]
        if len(alive_with_cards) == 1:
            forced = alive_with_cards[0]
            state['turn_index'] = forced
            state['forced_liar'] = True
            state['message'] = f"{state['players'][forced]['name']} majburiy LIAR chaqirishi kerak."
        else:
            state['forced_liar'] = False
            next_player = state['turn_index']
            state['message'] = f"{state['players'][next_player]['name']} yuradi yoki LIAR deyishi mumkin."

    def call_liar(self, player_index):
        state = self.state
        if state['phase'] != PLAYER_TURN:
            raise ValueError('Hozir e’tiroz bildirish mumkin emas.')
        if player_index != state['turn_index']:
            raise ValueError('Hozir siz LIAR deyolmaysiz.')
        if state['last_play'] is None:
            raise ValueError('Birinchi yurishda LIAR deyib bo‘lmaydi.')

        claimed_player = state['last_play']['player_index']
        cards = state['last_play']['cards']
        truth = all(card['rank'] in (state['table_card'], 'JOKER') for card in cards)
        loser = player_index if truth else claimed_player

        state['phase'] = RESOLVE_CHALLENGE
        eliminated = self._pull_trigger(state, loser)
        state['last_resolution'] = {
            'truth': truth,
            'loser_index': loser,
            'eliminated': eliminated,
            'revealed_cards': cards,
        }
        if eliminated:
            state['players'][loser]['eliminated'] = True
            state['players'][loser]['hand'] = []
            state['message'] = f"{state['players'][loser]['name']} revolver o‘qiga uchradi va o‘yindan chiqdi!"
        else:
            state['message'] = f"{state['players'][loser]['name']} omon qoldi. Yangi raund boshlanadi."

        alive = [p for p in state['players'] if not p.get('eliminated', False)]
        if len(alive) == 1:
            state['finished'] = True
            state['winner_id'] = alive[0]['id']
            state['phase'] = GAME_OVER
            state['message'] = f"{alive[0]['name']} g‘olib!"
        else:
            self.start_round(state)

    def _pull_trigger(self, state, player_index):
        player = state['players'][player_index]
        revolver = player['revolver']
        shot = revolver['current_shot']
        if shot >= 5:
            revolver['chambers'][5] = True
        fired = revolver['chambers'][shot]
        if fired:
            return True
        revolver['current_shot'] = min(shot + 1, 5)
        return False

    def _next_alive(self, state, current):
        for offset in range(1, len(state['players']) + 1):
            index = (current + offset) % len(state['players'])
            if not state['players'][index].get('eliminated', False):
                return index
        return current

    def public_state(self, player_id):
        state = self.state
        me = next((i for i, p in enumerate(state['players']) if p['id'] == player_id), None)
        if me is None:
            raise ValueError('Siz ushbu o‘yinda emassiz.')
        players = []
        for i, p in enumerate(state['players']):
            item = {
                'index': i,
                'name': p['name'],
                'is_bot': p.get('is_bot', False),
                'is_me': i == me,
                'card_count': len(p.get('hand', [])),
                'eliminated': p.get('eliminated', False),
                'shots': p['revolver']['current_shot'] if 'revolver' in p else 0,
            }
            players.append(item)
        return {
            'game_type': 'liars_deck',
            'code': state['code'],
            'capacity': state['capacity'],
            'started': state['started'],
            'finished': state['finished'],
            'winner_index': next((i for i, p in enumerate(state['players']) if p['id'] == state['winner_id']), None) if state['winner_id'] else None,
            'phase': state['phase'],
            'me_index': me,
            'players': players,
            'hand': state['players'][me].get('hand', []),
            'table_card': state['table_card'],
            'turn_index': state['turn_index'],
            'last_play': ({
                'player_index': state['last_play']['player_index'],
                'card_count': len(state['last_play']['cards']),
                'cards': state['last_play']['cards'] if state['phase'] == RESOLVE_CHALLENGE else None,
            } if state['last_play'] else None),
            'forced_liar': state.get('forced_liar', False),
            'last_resolution': state.get('last_resolution'),
            'message': state['message'],
            'chat': state.get('chat', []),
        }


class LiarsDiceEngine:
    def __init__(self, state=None):
        self.state = state or {}

    def create(self, room_code, capacity, host, dice_mode='traditional'):
        if dice_mode not in ('traditional', 'basic'):
            raise ValueError('Zar rejimi noto‘g‘ri.')
        state = {
            'game_type': 'liars_dice',
            'code': room_code,
            'capacity': capacity,
            'host_id': host['id'],
            'players': players_from([host]),
            'started': False,
            'finished': False,
            'winner_id': None,
            'phase': WAITING_FOR_PLAYERS,
            'dice_mode': dice_mode,
            'turn_index': None,
            'current_bid': None,
            'bidder_index': None,
            'last_resolution': None,
            'message': 'O‘yinchilar xonaga qo‘shilishini kutyapmiz.',
            'chat': [],
        }
        self.state = state
        return state

    def start_game(self, state=None):
        state = state or self.state
        if len(state['players']) < 2:
            raise ValueError('O‘yin boshlash uchun kamida 2 o‘yinchi kerak.')
        for player in state['players']:
            player.setdefault('lives', 2)
            player.setdefault('eliminated', False)
        self.start_round(state)

    def start_round(self, state=None):
        state = state or self.state
        alive = [i for i, p in enumerate(state['players']) if not p.get('eliminated', False)]
        if len(alive) == 1:
            state['finished'] = True
            state['winner_id'] = state['players'][alive[0]]['id']
            state['phase'] = GAME_OVER
            return
        for i in alive:
            state['players'][i]['dice'] = [random.randint(1, 6) for _ in range(5)]
            state['players'][i]['dice_count'] = 5
        state['current_bid'] = None
        state['bidder_index'] = None
        state['turn_index'] = alive[0]
        state['started'] = True
        state['phase'] = PLAYER_TURN
        state['last_resolution'] = None
        state['message'] = f"{state['players'][alive[0]]['name']} birinchi stavkani qo‘yadi."

    def bid(self, player_index, quantity, face_value):
        state = self.state
        if state['phase'] != PLAYER_TURN:
            raise ValueError('Hozir stavka berish mumkin emas.')
        if player_index != state['turn_index']:
            raise ValueError('Hozir sizning navbatingiz emas.')
        if not isinstance(quantity, int) or quantity < 1:
            raise ValueError('Miqdor 1 dan kam bo‘lmasligi kerak.')
        if face_value not in range(1, 7):
            raise ValueError('Zar qiymati 1 dan 6 gacha bo‘lishi kerak.')

        current = state['current_bid']
        if current is not None:
            cq, cf = current
            valid_raise = quantity > cq or (quantity == cq and face_value > cf)
            if not valid_raise:
                raise ValueError('Stavka oshishi kerak: miqdor yoki yuz qiymati kattaroq bo‘lsin.')

        state['current_bid'] = (quantity, face_value)
        state['bidder_index'] = player_index
        state['turn_index'] = self._next_alive(state, player_index)
        state['message'] = f"{state['players'][player_index]['name']} {quantity} ta {face_value} deydi."

    def call_liar(self, player_index):
        state = self.state
        if state['phase'] != PLAYER_TURN or state['current_bid'] is None:
            raise ValueError('Hozir LIAR chaqirish mumkin emas.')
        if player_index != state['turn_index']:
            raise ValueError('Hozir sizning navbatingiz emas.')

        quantity, face = state['current_bid']
        actual = self.count_dice(state, face)
        bidder = state['bidder_index']
        loser = player_index if actual >= quantity else bidder
        state['last_resolution'] = {
            'quantity': quantity,
            'face_value': face,
            'actual': actual,
            'loser_index': loser,
        }
        eliminated = self._give_poison(state, loser)
        if eliminated:
            state['message'] = f"{state['players'][loser]['name']} 2 zahar ichib o‘yindan chiqdi!"
        else:
            state['message'] = f"{state['players'][loser]['name']} 1 zahar ichdi."

        alive = [i for i, p in enumerate(state['players']) if not p.get('eliminated', False)]
        if len(alive) == 1:
            state['finished'] = True
            state['winner_id'] = state['players'][alive[0]]['id']
            state['phase'] = GAME_OVER
        else:
            self.start_round(state)

    def spot_on(self, player_index):
        state = self.state
        if state['phase'] != PLAYER_TURN or state['current_bid'] is None:
            raise ValueError('Hozir SPOT ON chaqirish mumkin emas.')
        if player_index != state['turn_index']:
            raise ValueError('Hozir sizning navbatingiz emas.')
        quantity, face = state['current_bid']
        actual = self.count_dice(state, face)
        bidder = state['bidder_index']
        loser = bidder if actual == quantity else player_index
        eliminated = self._give_poison(state, loser)
        state['last_resolution'] = {
            'quantity': quantity,
            'face_value': face,
            'actual': actual,
            'loser_index': loser,
        }
        alive = [i for i, p in enumerate(state['players']) if not p.get('eliminated', False)]
        if len(alive) == 1:
            state['finished'] = True
            state['winner_id'] = state['players'][alive[0]]['id']
            state['phase'] = GAME_OVER
        else:
            self.start_round(state)

    def count_dice(self, state, face_value):
        count = 0
        for player in state['players']:
            if player.get('eliminated', False):
                continue
            for die in player.get('dice', []):
                if state['dice_mode'] == 'traditional':
                    if face_value == 1:
                        count += die == 1
                    else:
                        count += die == face_value or die == 1
                else:
                    count += die == face_value
        return count

    def _give_poison(self, state, player_index):
        player = state['players'][player_index]
        player['lives'] = max(0, player['lives'] - 1)
        if player['lives'] == 0:
            player['eliminated'] = True
            return True
        return False

    def _next_alive(self, state, current):
        for offset in range(1, len(state['players']) + 1):
            index = (current + offset) % len(state['players'])
            if not state['players'][index].get('eliminated', False):
                return index
        return current

    def public_state(self, player_id):
        state = self.state
        me = next((i for i, p in enumerate(state['players']) if p['id'] == player_id), None)
        if me is None:
            raise ValueError('Siz ushbu o‘yinda emassiz.')
        players = []
        for i, p in enumerate(state['players']):
            players.append({
                'index': i,
                'name': p['name'],
                'is_bot': p.get('is_bot', False),
                'is_me': i == me,
                'lives': p.get('lives', 2),
                'eliminated': p.get('eliminated', False),
                'dice_count': len(p.get('dice', [])) if i == me or state['phase'] == RESOLVE_CHALLENGE else 5,
            })
        return {
            'game_type': 'liars_dice',
            'code': state['code'],
            'capacity': state['capacity'],
            'started': state['started'],
            'finished': state['finished'],
            'winner_index': next((i for i, p in enumerate(state['players']) if p['id'] == state['winner_id']), None) if state['winner_id'] else None,
            'phase': state['phase'],
            'dice_mode': state['dice_mode'],
            'me_index': me,
            'players': players,
            'dice': state['players'][me].get('dice', []) if not state['players'][me].get('eliminated', False) else [],
            'turn_index': state['turn_index'],
            'current_bid': state['current_bid'],
            'bidder_index': state['bidder_index'],
            'last_resolution': state['last_resolution'],
            'message': state['message'],
            'chat': state.get('chat', []),
        }


def players_from(players):
    result = []
    for p in players:
        item = dict(p)
        item.setdefault('eliminated', False)
        item.setdefault('lives', 2)
        item.setdefault('dice', [])
        result.append(item)
    return result

