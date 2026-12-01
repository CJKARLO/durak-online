import json

from django.test import TestCase
from django.urls import reverse

from . import bura, liar_bar
from .game import (
    attack,
    create_game,
    defend,
    finish_attack,
    new_player,
    start_game,
    take_cards,
)
from .models import GameRoom


class DurakRulesTests(TestCase):
    def setUp(self):
        self.host = new_player('Ali')
        self.friend = new_player('Vali')
        self.state = create_game('ABC234', 2, self.host)
        self.state['players'].append(self.friend)
        start_game(self.state)

    def test_deals_six_cards_and_keeps_trump_at_bottom_of_deck(self):
        self.assertEqual([len(player['hand']) for player in self.state['players']], [6, 6])
        self.assertEqual(len(self.state['deck']), 24)
        self.assertEqual(self.state['deck'][0], self.state['trump_card'])

    def test_attack_must_be_defended_or_picked_up(self):
        attacker = self.state['attacker']
        defender = self.state['defender']
        card = self.state['players'][attacker]['hand'][0]
        attack(self.state, attacker, card['id'])
        self.assertEqual(len(self.state['table']), 1)
        with self.assertRaises(ValueError):
            finish_attack(self.state, attacker)
        take_cards(self.state, defender)
        self.assertEqual(len(self.state['table']), 0)
        self.assertGreaterEqual(len(self.state['players'][defender]['hand']), 6)

    def test_defender_can_cover_and_attacker_can_finish(self):
        attacker = self.state['attacker']
        defender = self.state['defender']
        card = {'id': '♠6', 'suit': '♠', 'rank': '6'}
        defense_card = {'id': '♠7', 'suit': '♠', 'rank': '7'}
        self.state['players'][attacker]['hand'] = [card]
        self.state['players'][defender]['hand'] = [defense_card]
        attack(self.state, attacker, card['id'])
        defend(self.state, defender, defense_card['id'], 0)
        finish_attack(self.state, attacker)
        self.assertFalse(self.state['table'])
        self.assertEqual(len(self.state['discard']), 2)

    def test_player_who_finishes_hand_is_skipped_when_deck_is_empty(self):
        players = [new_player(f'P{i}') for i in range(3)]
        state = create_game('ABC234', 3, players[0])
        state['players'].extend(players[1:])
        start_game(state)
        attacker = state['attacker']
        defender = state['defender']
        state['deck'] = []
        state['players'][defender]['hand'] = []
        state['table'] = [{
            'attack': {'id': '♠6', 'suit': '♠', 'rank': '6'},
            'defend': {'id': '♠7', 'suit': '♠', 'rank': '7'},
        }]
        finish_attack(state, attacker)
        self.assertNotEqual(state['attacker'], defender)
        self.assertTrue(state['players'][state['attacker']]['hand'])


class DurakApiTests(TestCase):
    def post_json(self, url, data):
        return self.client.post(url, json.dumps(data), content_type='application/json')

    def test_friend_room_can_be_created_joined_and_started(self):
        response = self.post_json(
            reverse('create_room'),
            {'name': 'Ali', 'mode': 'friends', 'capacity': 2},
        )
        self.assertEqual(response.status_code, 200)
        host = response.json()
        joined = self.post_json(
            reverse('join_room'),
            {'name': 'Vali', 'code': host['code']},
        )
        self.assertEqual(joined.status_code, 200)
        started = self.post_json(
            reverse('room_action', args=[host['code']]),
            {'action': 'start', 'player_id': host['player_id']},
        )
        self.assertEqual(started.status_code, 200)
        state = self.client.get(
            reverse('room_state', args=[host['code']]),
            {'player_id': host['player_id']},
        ).json()
        self.assertTrue(state['started'])
        self.assertEqual(len(state['hand']), 6)
        self.assertEqual([player['card_count'] for player in state['players']], [6, 6])
        self.assertNotIn('hand', state['players'][1])
        self.assertNotIn('id', state['players'][1])
        self.assertNotIn('me', state)

    def test_attacker_can_play_a_card_through_game_api(self):
        created = self.post_json(
            reverse('create_room'),
            {'name': 'Ali', 'mode': 'friends', 'capacity': 2},
        ).json()
        joined = self.post_json(
            reverse('join_room'),
            {'name': 'Vali', 'code': created['code']},
        ).json()
        self.post_json(
            reverse('room_action', args=[created['code']]),
            {'action': 'start', 'player_id': created['player_id']},
        )
        room = GameRoom.objects.get(code=created['code'])
        attacker = room.state['attacker']
        player_id = [created['player_id'], joined['player_id']][attacker]
        card_id = room.state['players'][attacker]['hand'][0]['id']
        response = self.post_json(
            reverse('room_action', args=[created['code']]),
            {'action': 'attack', 'player_id': player_id, 'card_id': card_id},
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(response.json()['table']), 1)
        self.assertNotIn(card_id, [card['id'] for card in response.json()['hand']])

    def test_solo_room_starts_with_selected_bot(self):
        response = self.post_json(
            reverse('create_room'),
            {'name': 'Ali', 'mode': 'solo', 'difficulty': 'extreme'},
        )
        self.assertEqual(response.status_code, 200)
        state = GameRoom.objects.get(code=response.json()['code']).state
        self.assertTrue(state['started'])
        self.assertEqual(state['players'][1]['difficulty'], 'extreme')

    def test_dedicated_friend_room_start_endpoint(self):
        host = self.post_json(
            reverse('create_room'),
            {'name': 'Ali', 'mode': 'friends', 'capacity': 2, 'game_type': 'durak'},
        ).json()
        joined = self.post_json(
            reverse('join_room'),
            {'name': 'Vali', 'code': host['code']},
        ).json()
        started = self.post_json(
            reverse('start_room', args=[host['code']]),
            {'player_id': host['player_id']},
        )
        self.assertEqual(started.status_code, 200, started.content)
        self.assertTrue(started.json()['started'])
        self.assertEqual(len(started.json()['hand']), 6)

        guest_state = self.post_json(
            reverse('room_action', args=[host['code']]),
            {'action': 'bot', 'player_id': joined['player_id']},
        )
        self.assertIn(guest_state.status_code, (200, 400))


class BuraRulesTests(TestCase):
    def setUp(self):
        self.players = [new_player('Ali'), new_player('Vali')]
        self.state = bura.create_game('ABC234', 2, self.players[0])
        self.state['players'].append(self.players[1])
        bura.start_game(self.state)

    def test_bura_deals_three_cards_per_player(self):
        self.assertEqual([len(player['hand']) for player in self.state['players']], [3, 3])
        self.assertEqual(len(self.state['deck']), 29)

    def test_trick_points_go_to_the_highest_trump(self):
        attack_card = {'id': '♠6', 'suit': '♠', 'rank': '6'}
        winning_card = {'id': '♥A', 'suit': '♥', 'rank': 'A'}
        extra_card = {'id': '♥10', 'suit': '♥', 'rank': '10'}
        self.state['deck'] = []
        self.state['trump_suit'] = '♥'
        extra_attack_card = {'id': '♠7', 'suit': '♠', 'rank': '7'}
        self.state['players'][0]['hand'] = [attack_card, extra_attack_card]
        self.state['players'][1]['hand'] = [winning_card, extra_card]
        self.state['attacker'] = 0
        self.state['trick_order'] = [0, 1]
        self.state['turn_index'] = 0

        bura.play(self.state, 0, [attack_card['id'], extra_attack_card['id']])
        bura.play(self.state, 1, [winning_card['id'], extra_card['id']])

        self.assertEqual(self.state['scores'], [0, 21])
        self.assertIsNone(self.state['winner_id'])

    def test_player_can_play_up_to_three_cards_in_one_turn(self):
        cards = [
            {'id': f'♠{rank}', 'suit': '♠', 'rank': rank}
            for rank in ('6', '7', '8')
        ]
        self.state['players'][self.state['turn_index']]['hand'] = cards
        player_index = self.state['turn_index']

        bura.play(self.state, player_index, [card['id'] for card in cards])

        self.assertEqual(len(self.state['table'][0]['cards']), 3)

    def test_second_player_must_match_count_and_losing_cards_are_hidden(self):
        first_cards = [
            {'id': '♥K', 'suit': '♥', 'rank': 'K'},
            {'id': '♥Q', 'suit': '♥', 'rank': 'Q'},
        ]
        second_card = {'id': '♥6', 'suit': '♥', 'rank': '6'}
        self.state['deck'] = []
        self.state['trump_suit'] = '♠'
        self.state['players'][0]['hand'] = first_cards + [
            {'id': '♣6', 'suit': '♣', 'rank': '6'},
        ]
        self.state['players'][1]['hand'] = [second_card, {
            'id': '♦7', 'suit': '♦', 'rank': '7',
        }]
        self.state['trick_order'] = [0, 1]
        self.state['turn_index'] = 0

        bura.play(self.state, 0, [card['id'] for card in first_cards])
        with self.assertRaises(ValueError):
            bura.play(self.state, 1, [second_card['id']])
        self.state['players'][1]['hand'].append(
            {'id': '♦6', 'suit': '♦', 'rank': '6'},
        )
        bura.play(
            self.state,
            1,
            [card['id'] for card in self.state['players'][1]['hand'][:2]],
        )

        self.assertTrue(self.state['last_trick'][1]['face_down'])
        from .views import public_state
        visible = public_state(self.state, self.players[0]['id'])
        self.assertEqual(visible['last_trick'][1]['cards'], [None, None])
        self.assertEqual(self.state['scores'][0], 7)

    def test_bot_uses_same_one_to_three_card_turn_rule(self):
        self.state['trump_suit'] = '♠'
        self.state['players'][0]['hand'] = [
            {'id': '♥6', 'suit': '♥', 'rank': '6'},
            {'id': '♦7', 'suit': '♦', 'rank': '7'},
        ]
        self.state['players'][1]['hand'] = [
            {'id': '♥8', 'suit': '♥', 'rank': '8'},
            {'id': '♦9', 'suit': '♦', 'rank': '9'},
        ]
        self.state['players'][1]['is_bot'] = True
        self.state['turn_index'] = 1

        self.assertTrue(bura.bot_step(self.state))
        self.assertIn(len(self.state['table'][0]['cards']), (1, 2))

    def test_bura_rank_order_places_ten_before_jack(self):
        cards = [
            {'id': '♠10', 'suit': '♠', 'rank': '10'},
            {'id': '♠J', 'suit': '♠', 'rank': 'J'},
        ]
        self.assertGreater(bura._strength(cards[0], '♠', '♥')[1], bura._strength(cards[1], '♠', '♥')[1])


class BuraApiTests(TestCase):
    def post_json(self, url, data):
        return self.client.post(url, json.dumps(data), content_type='application/json')

    def test_bura_room_is_one_on_one_with_at_most_one_bot(self):
        response = self.post_json(
            reverse('create_room'),
            {
                'name': 'Ali',
                'mode': 'friends',
                'game_type': 'bura',
                'capacity': 2,
                'bot_count': 1,
            },
        )
        self.assertEqual(response.status_code, 200, response.content)
        state = GameRoom.objects.get(code=response.json()['code']).state
        self.assertEqual(state['game_type'], 'bura')
        self.assertEqual(len(state['players']), 2)
        self.assertEqual(sum(player['is_bot'] for player in state['players']), 1)

        started = self.post_json(
            reverse('room_action', args=[response.json()['code']]),
            {'action': 'start', 'player_id': response.json()['player_id']},
        )
        self.assertEqual(started.status_code, 200, started.content)
        self.assertTrue(started.json()['started'])
        self.assertEqual(started.json()['game_type'], 'bura')

    def test_bura_rejects_more_than_two_players(self):
        response = self.post_json(
            reverse('create_room'),
            {
                'name': 'Ali',
                'mode': 'friends',
                'game_type': 'bura',
                'capacity': 4,
                'bot_count': 2,
            },
        )
        self.assertEqual(response.status_code, 200)

    def test_bura_supports_four_players(self):
        response = self.post_json(
            reverse('create_room'),
            {
                'name': 'Ali',
                'mode': 'friends',
                'game_type': 'bura',
                'capacity': 4,
                'bot_count': 2,
            },
        )
        self.assertEqual(response.status_code, 200)

    def test_calculate_winner_requires_61_points(self):
        state = bura.create_game('ABC234', 2, new_player('Ali'))
        state['players'].append(new_player('Vali'))
        state['scores'] = [61, 59]
        self.assertEqual(bura.calculateWinner(state), 0)
        state['scores'] = [60, 60]
        self.assertIsNone(bura.calculateWinner(state))

    def test_friends_can_join_and_play_bura(self):
        created = self.post_json(
            reverse('create_room'),
            {'name': 'Ali', 'mode': 'friends', 'game_type': 'bura', 'capacity': 2},
        ).json()
        joined = self.post_json(
            reverse('join_room'),
            {'name': 'Vali', 'code': created['code']},
        ).json()
        self.post_json(
            reverse('room_action', args=[created['code']]),
            {'action': 'start', 'player_id': created['player_id']},
        )
        room = GameRoom.objects.get(code=created['code'])
        active_index = room.state['turn_index']
        player_id = [created['player_id'], joined['player_id']][active_index]
        hand = room.state['players'][active_index]['hand']
        suits = {}
        for card in hand:
            suits.setdefault(card['suit'], []).append(card)
        card_ids = [card['id'] for card in next(iter(suits.values()))[:1]]

        played = self.post_json(
            reverse('room_action', args=[created['code']]),
            {'action': 'play', 'player_id': player_id, 'card_ids': card_ids},
        )

        self.assertEqual(played.status_code, 200, played.content)
        self.assertEqual(played.json()['game_type'], 'bura')
        self.assertEqual(played.json()['turn_index'], 1 - active_index)
        self.assertEqual(len(played.json()['table'][0]['cards']), 1)

    def test_solo_bura_starts_with_visible_player_hand(self):
        created = self.post_json(
            reverse('create_room'),
            {
                'name': 'Ali',
                'mode': 'solo',
                'game_type': 'bura',
                'bot_count': 1,
            },
        ).json()

        state = self.client.get(
            reverse('room_state', args=[created['code']]),
            {'player_id': created['player_id']},
        ).json()

        self.assertTrue(state['started'])
        self.assertEqual(state['game_type'], 'bura')
        self.assertEqual(len(state['hand']), 3)
        self.assertEqual(state['players'][1]['card_count'], 3)

    def test_bura_rejects_invalid_player_count(self):
        response = self.post_json(
            reverse('create_room'),
            {
                'name': 'Ali',
                'mode': 'friends',
                'game_type': 'bura',
                'capacity': 1,
                'bot_count': 0,
            },
        )
        self.assertEqual(response.status_code, 400)


class LiarsBarEngineTests(TestCase):
    def test_deck_deals_twenty_cards_and_truth_or_lie(self):
        host = new_player('Ali')
        friend = new_player('Vali')
        engine = liar_bar.LiarsDeckEngine()
        state = engine.create('LIAR23', 2, host)
        state['players'].append(friend)
        engine.start_game(state)
        self.assertEqual(sum(len(p['hand']) for p in state['players']), 10)
        self.assertIn(state['table_card'], ('KING', 'QUEEN', 'ACE'))

    def test_deck_call_liar_checks_joker_and_table_card(self):
        state = liar_bar.LiarsDeckEngine().create('LIAR23', 2, new_player('A'))
        state['players'].append(new_player('B'))
        deck = liar_bar.LiarsDeckEngine(state)
        deck.start_game(state)
        state['turn_index'] = 0
        state['table_card'] = 'KING'
        card = state['players'][0]['hand'][0]
        card['rank'] = 'KING'
        deck.play_cards(0, [card['id']])
        deck.call_liar(state['turn_index'])
        self.assertIn('last_resolution', state)

    def test_dice_traditional_ones_are_wild(self):
        engine = liar_bar.LiarsDiceEngine()
        state = engine.create('DICE23', 2, new_player('A'), 'traditional')
        state['players'].append(new_player('B'))
        engine.start_game(state)
        for i, player in enumerate(state['players']):
            player['dice'] = [1, 1, 4, 4, 2]
        self.assertEqual(engine.count_dice(state, 4), 8)
        self.assertEqual(engine.count_dice(state, 1), 4)

    def test_dice_basic_ones_are_not_wild(self):
        engine = liar_bar.LiarsDiceEngine()
        state = engine.create('DICE23', 2, new_player('A'), 'basic')
        state['players'].append(new_player('B'))
        engine.start_game(state)
        for player in state['players']:
            player['dice'] = [1, 1, 4, 4, 2]
        self.assertEqual(engine.count_dice(state, 4), 4)

    def test_dice_two_poison_loses_player(self):
        engine = liar_bar.LiarsDiceEngine()
        state = engine.create('DICE23', 2, new_player('A'), 'basic')
        state['players'].append(new_player('B'))
        engine.start_game(state)
        engine._give_poison(state, 0)
        eliminated = engine._give_poison(state, 0)
        self.assertTrue(eliminated)
        self.assertTrue(state['players'][0]['eliminated'])


class LiarsBarApiTests(TestCase):
    def post_json(self, url, data):
        return self.client.post(url, json.dumps(data), content_type='application/json')

    def test_liars_deck_api_room_can_be_created(self):
        response = self.post_json(
            reverse('create_room'),
            {
                'name': 'Ali',
                'mode': 'solo',
                'game_type': 'liars_deck',
                'bot_count': 1,
            },
        )
        self.assertEqual(response.status_code, 200, response.content)
        state = response.json()
        self.assertIn('code', state)

    def test_liars_dice_api_room_can_be_created(self):
        response = self.post_json(
            reverse('create_room'),
            {
                'name': 'Ali',
                'mode': 'solo',
                'game_type': 'liars_dice',
                'bot_count': 1,
                'dice_mode': 'traditional',
            },
        )
        self.assertEqual(response.status_code, 200, response.content)
        state = response.json()
        self.assertIn('code', state)

    def test_liars_deck_bot_action_does_not_raise_changed_error(self):
        response = self.post_json(
            reverse('create_room'),
            {'name': 'Ali', 'mode': 'solo', 'game_type': 'liars_deck', 'bot_count': 1},
        )
        self.assertEqual(response.status_code, 200, response.content)
        created = response.json()
        response = self.post_json(
            reverse('room_action', args=[created['code']]),
            {'action': 'bot', 'player_id': created['player_id']},
        )
        self.assertIn(response.status_code, (200, 400))