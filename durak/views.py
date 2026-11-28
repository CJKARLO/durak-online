import json
import secrets
import string
import uuid

from django.db import IntegrityError, transaction
from django.http import Http404
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from . import bura, game as durak
from .game import (
    DIFFICULTIES,
    DIFFICULTY_NAMES,
    new_player,
)
from .models import GameRoom


def home(request):
    return render(request, 'durak/index.html', {'difficulties': DIFFICULTY_NAMES})


def read_payload(request):
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError('So‘rov ma’lumotlari noto‘g‘ri.')
    if not isinstance(data, dict):
        raise ValueError('So‘rov ma’lumotlari noto‘g‘ri.')
    return data


def json_error(message, status=400):
    return JsonResponse({'error': message}, status=status)


def player_index(state, player_id):
    return next(
        (index for index, player in enumerate(state['players']) if player['id'] == player_id),
        None,
    )


def public_state(state, player_id):
    index = player_index(state, player_id)
    if index is None:
        raise ValueError('Siz ushbu xonada o‘yinchi emassiz.')
    game_type = state.get('game_type', 'durak')

    def public_bura_table(plays):
        return [
            {
                'player_index': play['player_index'],
                'face_down': play.get('face_down', False),
                'cards': (
                    [None] * len(play['cards'])
                    if play.get('face_down')
                    else play['cards']
                ),
            }
            for play in plays
        ]

    return {
        'code': state['code'],
        'game_type': game_type,
        'capacity': state['capacity'],
        'started': state['started'],
        'finished': state['finished'],
        'winner_index': player_index(state, state['winner_id']) if state['winner_id'] else None,
        'me_index': index,
        'players': [
            {
                'index': player_index(state, player['id']),
                'name': player['name'],
                'is_bot': player['is_bot'],
                'card_count': len(player['hand']),
                'is_me': player['id'] == player_id,
                'is_host': player['id'] == state['host_id'],
            }
            for player in state['players']
        ],
        'hand': state['players'][index]['hand'],
        'table': (
            public_bura_table(state['table'])
            if game_type == 'bura' else state['table']
        ),
        'last_trick': (
            public_bura_table(state.get('last_trick', []))
            if game_type == 'bura' else []
        ),
        'trump_suit': state['trump_suit'],
        'trump_card': state['trump_card'],
        'deck_count': len(state['deck']),
        'manual_drawing': state.get('manual_drawing', False),
        'draw_index': state.get('draw_index'),
        'draw_target': state.get('draw_target'),
        'can_draw': (
            state.get('manual_drawing', False)
            and state.get('draw_index') == index
        ),
        'attacker': state['attacker'],
        'defender': state['defender'],
        'defender_limit': state['defender_limit'],
        'message': state['message'],
        'scores': state.get('scores', []),
        'turn_index': state.get('turn_index'),
        'can_declare': (
            state.get('game_type') == 'bura'
            and state.get('turn_index') == index
            and sum(
                card['suit'] == state['trump_suit']
                for card in state['players'][index]['hand']
            ) >= 3
        ),
        'chat': state.get('chat', []),
    }


def create_code():
    alphabet = string.ascii_uppercase.replace('I', '').replace('O', '') + '23456789'
    return ''.join(secrets.choice(alphabet) for _ in range(6))


@require_POST
def create_room(request):
    try:
        data = read_payload(request)
        name = str(data.get('name', '')).strip()[:18]
        mode = data.get('mode', 'friends')
        difficulty = data.get('difficulty', 'normal')
        capacity = data.get('capacity', 2)
        game_type = data.get('game_type', 'durak')
        bot_count = data.get('bot_count', 1 if mode == 'solo' else 0)
        if not isinstance(bot_count, int) or isinstance(bot_count, bool):
            return json_error('Botlar soni noto‘g‘ri.')
        if not name:
            return json_error('Ismingizni kiriting.')
        if mode not in ('friends', 'solo'):
            return json_error('O‘yin turi noto‘g‘ri.')
        if game_type not in ('durak', 'bura'):
            return json_error('Tanlangan o‘yin topilmadi.')
        if game_type == 'bura' and mode == 'friends' and capacity != 2:
            return json_error('Bura faqat 2 o‘yinchi bilan o‘ynaladi.')
        if game_type == 'bura' and not 0 <= bot_count <= 1:
            return json_error('Bura uchun ko‘pi bilan 1 bot tanlang.')
        if difficulty not in DIFFICULTIES:
            return json_error('Bot darajasi noto‘g‘ri.')
        if mode == 'solo':
            if not 1 <= bot_count <= 3:
                return json_error('Botlar soni 1 dan 3 gacha bo‘lishi kerak.')
            capacity = 2 if game_type == 'bura' else bot_count + 1
        elif capacity not in (2, 3, 4):
            return json_error('O‘yinchilar soni 2, 3 yoki 4 bo‘lishi kerak.')
        elif not 0 <= bot_count < capacity:
            return json_error('Botlar soni xona sig‘imidan kam bo‘lishi kerak.')
        host = new_player(name)
        engine = bura if game_type == 'bura' else durak
        if game_type == 'bura':
            state = engine.create_game(
                create_code(), capacity, host, bot_count, difficulty,
            )
        else:
            state = engine.create_game(
                create_code(), capacity, host,
                difficulty if bot_count else None, bot_count,
            )
        if mode == 'solo':
            engine.start_game(state)
        try:
            room = GameRoom.objects.create(code=state['code'], state=state)
        except IntegrityError:
            return json_error('Xona yaratishda xatolik. Qayta urinib ko‘ring.', 503)
        return JsonResponse({'code': room.code, 'player_id': host['id']})
    except ValueError as exc:
        return json_error(str(exc))


@require_POST
def join_room(request):
    try:
        data = read_payload(request)
        name = str(data.get('name', '')).strip()[:18]
        code = str(data.get('code', '')).strip().upper()
        if not name:
            return json_error('Ismingizni kiriting.')
        if len(code) != 6:
            return json_error('Xona kodi 6 ta belgidan iborat.')
        with transaction.atomic():
            room = get_object_or_404(GameRoom.objects.select_for_update(), code=code)
            state = room.state
            if state['started']:
                return json_error('Bu xonadagi o‘yin allaqon boshlangan.')
            if len(state['players']) >= state['capacity']:
                return json_error('Xona to‘la.')
            player = new_player(name)
            state['players'].append(player)
            room.state = state
            room.save(update_fields=['state', 'updated_at'])
        return JsonResponse({'code': code, 'player_id': player['id']})
    except (GameRoom.DoesNotExist, Http404):
        return json_error('Bunday xona topilmadi.', 404)
    except ValueError as exc:
        return json_error(str(exc))


@require_GET
def room_state(request, code):
    try:
        room = GameRoom.objects.get(code=code.upper())
        player_id = request.GET.get('player_id', '')
        return JsonResponse(public_state(room.state, player_id))
    except GameRoom.DoesNotExist:
        return json_error('Bunday xona topilmadi.', 404)
    except ValueError as exc:
        return json_error(str(exc), 403)


@require_POST
def room_action(request, code):
    try:
        data = read_payload(request)
        player_id = str(data.get('player_id', ''))
        with transaction.atomic():
            room = get_object_or_404(GameRoom.objects.select_for_update(), code=code.upper())
            state = room.state
            index = player_index(state, player_id)
            if index is None:
                return json_error('Siz ushbu xonada o‘yinchi emassiz.', 403)
            action = data.get('action')
            if action == 'start':
                if player_id != state['host_id']:
                    return json_error('O‘yinni faqat xona egasi boshlaydi.', 403)
                if state['started']:
                    return json_error('O‘yin allaqachon boshlangan.')
                engine = bura if state.get('game_type') == 'bura' else durak
                engine.start_game(state)
            elif state.get('game_type') == 'bura' and action == 'play':
                bura.play(state, index, data.get('card_ids'))
            elif state.get('game_type') == 'bura' and action == 'declare':
                bura.declare_bura(state, index)
            elif state.get('game_type') == 'durak' and action == 'attack':
                durak.attack(state, index, str(data.get('card_id', '')))
            elif state.get('game_type') == 'durak' and action == 'defend':
                durak.defend(
                    state, index, str(data.get('card_id', '')),
                    int(data.get('attack_index', -1)),
                )
            elif state.get('game_type') == 'durak' and action == 'take':
                durak.take_cards(state, index)
            elif state.get('game_type') == 'durak' and action == 'finish':
                durak.finish_attack(state, index)
            elif action == 'draw':
                if state.get('game_type') == 'bura':
                    bura.draw_card(state, index)
                else:
                    durak.draw_card(state, index)
            elif action == 'chat':
                text = str(data.get('text', '')).strip()[:300]
                sticker = str(data.get('sticker', '')).strip()[:16]
                if not text and not sticker:
                    return json_error('Xabar bo‘sh bo‘lmasligi kerak.')
                state.setdefault('chat', [])
                state['chat'].append({
                    'id': uuid.uuid4().hex,
                    'player_id': player_id,
                    'name': state['players'][index]['name'],
                    'text': text,
                    'sticker': sticker,
                    'created_at': timezone.now().isoformat(),
                })
                state['chat'] = state['chat'][-100:]
            elif action == 'bot':
                if not any(player['is_bot'] for player in state['players']):
                    return json_error('Bu xonada bot yo‘q.')
                changed = False
                engine = bura if state.get('game_type') == 'bura' else durak
                bot_steps = 1 if state.get('game_type') == 'bura' else len(state['players']) * 2 + 2
                for _ in range(bot_steps):
                    if not engine.bot_step(state):
                        break
                    changed = True
            else:
                return json_error('Noma’lum o‘yin amali.')
            if action != 'bot':
                changed = True
            if action != 'bot' or changed:
                room.state = state
                room.save(update_fields=['state', 'updated_at'])
        return JsonResponse(public_state(state, player_id))
    except (GameRoom.DoesNotExist, Http404):
        return json_error('Bunday xona topilmadi.', 404)
    except (ValueError, TypeError) as exc:
        return json_error(str(exc) or 'So‘rov ma’lumotlari noto‘g‘ri.')


@require_POST
def start_room(request, code):
    try:
        data = read_payload(request)
        player_id = str(data.get('player_id', ''))
        with transaction.atomic():
            room = get_object_or_404(GameRoom.objects.select_for_update(), code=code.upper())
            state = room.state
            if player_index(state, player_id) is None:
                return json_error('Siz ushbu xonada o‘yinchi emassiz.', 403)
            if player_id != state['host_id']:
                return json_error('O‘yinni faqat xona egasi boshlaydi.', 403)
            if state['started']:
                return JsonResponse(public_state(state, player_id))
            if len(state['players']) < 2:
                return json_error('O‘yinni boshlash uchun kamida 2 o‘yinchi kerak.')
            engine = bura if state.get('game_type') == 'bura' else durak
            engine.start_game(state)
            room.state = state
            room.save(update_fields=['state', 'updated_at'])
        return JsonResponse(public_state(state, player_id))
    except (GameRoom.DoesNotExist, Http404):
        return json_error('Bunday xona topilmadi.', 404)
    except (ValueError, TypeError) as exc:
        return json_error(str(exc) or 'So‘rov ma’lumotlari noto‘g‘ri.')