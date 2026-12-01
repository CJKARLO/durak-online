(() => {
  const $ = (selector) => document.querySelector(selector);
  const lobby = $('#lobby');
  const room = $('#room');
  const lobbyError = $('#lobby-error');
  const tabs = document.querySelectorAll('.tab');
  const gameOptions = document.querySelectorAll('.game-option');
  let capacity = 2;
  let selectedGame = 'durak';
  let current = null;
  let selectedCard = null;
  let selectedBuraCards = [];
  let selectedLiarCards = [];
  let polling = null;
  let busy = false;
  let toastTimer;

  function csrfToken() {
    return document.querySelector('[name=csrfmiddlewaretoken]').value;
  }

  async function request(url, body) {
    const response = await fetch(url, {
      method: body === undefined ? 'GET' : 'POST',
      headers: body === undefined ? {} : {
        'Content-Type': 'application/json',
        'X-CSRFToken': csrfToken(),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const contentType = response.headers.get('content-type') || '';
    const text = await response.text();
    if (!contentType.includes('application/json')) {
      throw new Error(`Server JSON o‘rniga javob berdi (HTTP ${response.status}). Sahifani yangilang va qayta urinib ko‘ring.`);
    }
    let data;
    try {
      data = JSON.parse(text);
    } catch (_error) {
      throw new Error('Server javobi noto‘g‘ri formatda. Sahifani yangilang.');
    }
    if (!response.ok) throw new Error(data.error || 'So‘rov bajarilmadi.');
    return data;
  }

  function showError(message) {
    lobbyError.textContent = message;
    lobbyError.classList.add('visible');
  }

  function showToast(message) {
    const toast = $('#toast');
    toast.textContent = message;
    toast.classList.add('visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('visible'), 2300);
  }

  function currentIdentity() {
    return {
      code: sessionStorage.getItem('durak-code'),
      playerId: sessionStorage.getItem('durak-player'),
    };
  }

  async function enterRoom(result) {
    sessionStorage.setItem('durak-code', result.code);
    sessionStorage.setItem('durak-player', result.player_id);
    lobby.classList.add('hidden');
    room.classList.remove('hidden');
    $('#room-code').textContent = result.code;
    await refresh();
    clearInterval(polling);
    polling = setInterval(refresh, 2000);
  }

  async function refresh() {
    if (busy) return;
    const identity = currentIdentity();
    if (!identity.code || !identity.playerId) return;
    try {
      let state = await request(`/api/rooms/${identity.code}/state/?player_id=${encodeURIComponent(identity.playerId)}`);
      if (state.started && !state.finished && state.players.some((player) => player.is_bot)) {
        state = await request(`/api/rooms/${identity.code}/action/`, { action: 'bot', player_id: identity.playerId });
      }
      render(state);
    } catch (error) {
      showToast(error.message);
    }
  }

  function cardMarkup(card, extraClass = '') {
    const red = card.suit === '♥' || card.suit === '♦';
    const rank = card.rank;
    return `<div class="playing-card ${red ? 'red' : ''} ${extraClass}" data-card="${card.id}">
      <span class="corner top"><b>${rank}</b><i>${card.suit}</i></span>
      <span class="card-center">${card.suit}</span>
      <span class="corner bottom"><b>${rank}</b><i>${card.suit}</i></span>
    </div>`;
  }

  function selectedCardAction(state, card) {
    if (!card || state.finished || state.manual_drawing) return null;
    if (state.game_type === 'bura') {
      return state.turn_index === state.me_index
        ? { action: 'play', card_ids: selectedBuraCards }
        : null;
    }
    if (state.me_index === state.defender) {
      const attackIndex = state.table.findIndex((pair) => !pair.defend);
      if (attackIndex === -1) return null;
      const target = state.table[attackIndex].attack;
      const higherRank = ['6', '7', '8', '9', '10', 'J', 'Q', 'K', 'A'].indexOf(card.rank)
        > ['6', '7', '8', '9', '10', 'J', 'Q', 'K', 'A'].indexOf(target.rank);
      if ((card.suit === target.suit && higherRank)
        || (card.suit === state.trump_suit && target.suit !== state.trump_suit)) {
        return { action: 'defend', card_id: card.id, attack_index: attackIndex };
      }
      return null;
    }
    if (state.me_index !== state.attacker || state.table.length >= state.defender_limit) return null;
    if (!state.table.length) return { action: 'attack', card_id: card.id };
    if (state.table.some((pair) => !pair.defend)) return null;
    const tableRanks = new Set(state.table.flatMap((pair) => [pair.attack.rank, pair.defend.rank]));
    return tableRanks.has(card.rank) ? { action: 'attack', card_id: card.id } : null;
  }

  async function performAction(action, extra = {}) {
    if (busy) return;
    busy = true;
    try {
      const identity = currentIdentity();
      const state = await request(`/api/rooms/${identity.code}/action/`, {
        action,
        player_id: identity.playerId,
        ...extra,
      });
      selectedCard = null;
      selectedBuraCards = [];
      selectedLiarCards = [];
      render(state);
    } catch (error) {
      showToast(error.message);
    } finally {
      busy = false;
    }
  }

  function render(state) {
    current = state;
    renderChat(state.chat || []);
    const identity = currentIdentity();
    $('#room-code').textContent = state.code;
    const waiting = !state.started;
    const isBura = state.game_type === 'bura';
    const isLiarDeck = state.game_type === 'liars_deck';
    const isLiarDice = state.game_type === 'liars_dice';
    $('#lobby-waiting').classList.toggle('hidden', !waiting);
    $('#game-board').classList.toggle('hidden', waiting);
    $('#liar-panel').classList.toggle('hidden', !(isLiarDeck || isLiarDice));
    $('#liar-deck-area').classList.toggle('hidden', !isLiarDeck);
    $('#liar-dice-area').classList.toggle('hidden', !isLiarDice);
    $('.game-status').classList.toggle('hidden', isBura || isLiarDeck || isLiarDice);
    $('#opponents').classList.toggle('hidden', isBura);
    $('.table-area').classList.toggle('hidden', isBura || isLiarDeck || isLiarDice);
    $('.action-bar').classList.toggle('hidden', isBura || isLiarDeck || isLiarDice);
    $('.game-board > .hand-wrap').classList.toggle('hidden', isBura || isLiarDeck || isLiarDice);
    if (waiting) {
      const spots = state.players.map((player, index) => `<div class="waiting-player"><span class="avatar">${index === 0 ? '♠' : '♣'}</span><div><strong>${escapeHtml(player.name)}</strong><small>${player.is_me ? 'Siz' : player.is_host ? 'Xona egasi' : 'O‘yinchi'}</small></div><span class="player-ready">●</span></div>`);
      for (let index = state.players.length; index < state.capacity; index += 1) {
        spots.push('<div class="waiting-player empty-seat"><span class="avatar">＋</span><div><strong>O‘yinchi kutilmoqda</strong><small>Kod orqali qo‘shiladi</small></div><span class="seat-open">BO‘SH</span></div>');
      }
      $('#waiting-players').innerHTML = spots.join('');
      $('#waiting-count').textContent = `${state.players.length} / ${state.capacity} o‘yinchi`;
      $('#start-game').disabled = !state.players[state.me_index]?.is_host || state.players.length < 2;
      return;
    }
    if (isBura) {
      $('#bura-scores').innerHTML = state.players.map((player) => `
        <div class="bura-score ${player.index === state.turn_index ? 'is-active' : ''}">
          <strong>${escapeHtml(player.name)}${player.is_me ? ' (siz)' : ''}</strong>
          <span>${state.scores[player.index] || 0} ochko</span>
          <small>${player.card_count} karta${player.is_bot ? ' · bot' : ''}</small>
        </div>`).join('');
      $('#bura-trump-card').innerHTML = state.trump_card ? cardMarkup(state.trump_card) : '';
      $('#bura-trump-label').textContent = `Kozir ${state.trump_suit}`;
      $('#bura-deck-count').textContent = `${state.deck_count} ta`;
      const displayedTrick = state.table.length ? state.table : state.last_trick;
      $('#bura-table').innerHTML = displayedTrick.length
        ? displayedTrick.map((item) => `<div class="bura-played-card">${item.cards.map((card) => card ? cardMarkup(card) : '<div class="card-back bura-card-back"></div>').join('')}<small>${escapeHtml(state.players[item.player_index].name)}${item.face_down ? ' · yopiq' : ''}</small></div>`).join('')
        : '<span class="bura-empty">Kartani birinchi bo‘lib tashlang</span>';
      $('#bura-turn').textContent = state.turn_index === state.me_index
        ? 'Sizning navbatingiz — kartani tanlang.'
        : `${escapeHtml(state.players[state.turn_index]?.name || '')} yurishini kuting.`;
      const opponent = state.players.find((player) => !player.is_me);
      const requiredCount = state.table.length ? state.table[0].cards.length : null;
      const maxSelection = requiredCount || Math.min(3, state.hand.length, opponent?.card_count || 0);
      if (selectedBuraCards.length > maxSelection) {
        selectedBuraCards = selectedBuraCards.slice(0, maxSelection);
      }
      $('#bura-declare').classList.toggle('hidden', !state.can_declare);
      $('#bura-molodka').classList.toggle('hidden', !state.can_declare_molodka);
      $('#bura-selected-count').textContent = requiredCount
        ? `${selectedBuraCards.length} / ${requiredCount} ta tanlandi`
        : `${selectedBuraCards.length} ta tanlandi`;
      $('#bura-play-cards').disabled = (
        state.turn_index !== state.me_index
        || selectedBuraCards.length < 1
        || selectedBuraCards.length > maxSelection
        || (requiredCount !== null && selectedBuraCards.length !== requiredCount)
      );
    }
    if (isLiarDeck) {
      $('#liar-scores').innerHTML = state.players.map((p) => `<div class="liar-score ${p.eliminated ? 'eliminated' : ''}"><strong>${escapeHtml(p.name)}</strong><span>${p.eliminated ? 'Chiqdi' : `${p.card_count} karta · ${p.shots}/5 ovoz`}</span></div>`).join('');
      $('#liar-table-card').textContent = state.table_card;
      $('#liar-message').textContent = state.message;
      $('#liar-hand').innerHTML = state.hand.map((card) => `<button class="liar-card ${selectedLiarCards.includes(card.id) ? 'selected' : ''}" data-liar-card="${card.id}" type="button">${escapeHtml(card.rank)}</button>`).join('');
      document.querySelectorAll('[data-liar-card]').forEach((button) => button.addEventListener('click', () => {
        if (state.turn_index !== state.me_index) return;
        if (selectedLiarCards.includes(button.dataset.liarCard)) selectedLiarCards = selectedLiarCards.filter((id) => id !== button.dataset.liarCard);
        else if (selectedLiarCards.length < 3) selectedLiarCards.push(button.dataset.liarCard);
        render(state);
      }));
      $('#liar-call').disabled = state.turn_index !== state.me_index || state.last_play === null;
    }
    if (isLiarDice) {
      $('#liar-scores').innerHTML = state.players.map((p) => `<div class="liar-score ${p.eliminated ? 'eliminated' : ''}"><strong>${escapeHtml(p.name)}</strong><span>${p.eliminated ? 'Chiqdi' : `${p.lives} zahar`}</span></div>`).join('');
      $('#liar-message').textContent = `${state.message}${state.current_bid ? ` · Stavka: ${state.current_bid[0]} ta ${state.current_bid[1]}` : ''}`;
      $('#liar-dice').innerHTML = state.dice.map((die) => `<span class="liar-die">${die}</span>`).join('');
      const myTurn = state.turn_index === state.me_index;
      $('#dice-bid').disabled = !myTurn;
      $('#dice-liar').disabled = !myTurn || state.current_bid === null;
      $('#dice-spot').disabled = !myTurn || state.current_bid === null;
    }
    $('#game-message').textContent = state.message;
    $('#deck-status').textContent = state.deck_count ? `${state.deck_count} ta kartа kolodada` : 'Koloda tugadi';
    $('#trump-card').innerHTML = state.trump_card ? cardMarkup(state.trump_card) : '';
    $('#trump-label').textContent = state.trump_suit ? `Kozir ${state.trump_suit}` : '';
    $('#deck-count-label').textContent = `${state.deck_count} ta`;
    $('#deck-cards').innerHTML = state.deck_count ? '<div class="card-back"></div><div class="card-back back-two"></div>' : '<div class="deck-empty">—</div>';
    $('#deck-cards').classList.toggle('can-draw', Boolean(state.can_draw));
    $('#deck-cards').onclick = state.can_draw ? () => performAction('draw') : null;
    $('#bura-deck-count').onclick = state.can_draw ? () => performAction('draw') : null;
    $('#bura-deck-count').classList.toggle('can-draw', Boolean(state.can_draw));
    $('#opponents').innerHTML = state.players.filter((player) => !player.is_me).map((player) => {
      const role = player.index === state.attacker ? 'HUJUMCHI' : player.index === state.defender ? 'HIMOYACHI' : 'O‘YINCHI';
      const active = player.index === state.attacker || player.index === state.defender;
      const backs = Array.from({ length: Math.min(player.card_count, 6) }, (_, index) => `<i style="--i:${index}"></i>`).join('');
      return `<div class="opponent ${active ? 'is-active' : ''}"><div class="opponent-avatar">${player.is_bot ? '🤖' : escapeHtml(player.name.slice(0, 1).toUpperCase())}</div><strong>${escapeHtml(player.name)}${player.is_me ? ' (siz)' : ''}</strong><span>${role}</span><div class="opponent-cards">${backs}</div><small>${player.card_count} karta</small></div>`;
    }).join('');
    if (!isBura) {
      $('#card-table').innerHTML = state.table.map((pair) => `<div class="table-pair">${cardMarkup(pair.attack, 'attack-on-table')}${pair.defend ? cardMarkup(pair.defend, 'defense-on-table') : '<div class="card-placeholder"></div>'}</div>`).join('');
    }
    const handElement = isBura ? $('#bura-player-hand') : $('#player-hand');
    handElement.innerHTML = state.hand.map((card) => cardMarkup(
      card,
      (isBura ? selectedBuraCards.includes(card.id) : selectedCard === card.id) ? 'selected' : '',
    )).join('');
    $(isBura ? '#bura-hand-count' : '#hand-count').textContent = `${state.hand.length} ta`;
    handElement.querySelectorAll('.playing-card').forEach((el) => {
      el.addEventListener('click', () => {
        const card = state.hand.find((item) => item.id === el.dataset.card);
        if (isBura) {
          if (state.turn_index !== state.me_index) return;
          const requiredCount = state.table.length ? state.table[0].cards.length : null;
          const selectionLimit = requiredCount || Math.min(
            3,
            state.hand.length,
            state.players.find((player) => !player.is_me)?.card_count || 0,
          );
          if (selectedBuraCards.includes(card.id)) {
            selectedBuraCards = selectedBuraCards.filter((id) => id !== card.id);
          } else if (selectedBuraCards.length < selectionLimit) {
            selectedBuraCards = [...selectedBuraCards, card.id];
          } else {
            showToast(requiredCount
              ? `Raqib ${requiredCount} ta karta tashladi.`
              : 'Ko‘pi bilan 3 ta karta tashlang.');
            return;
          }
          render(state);
          return;
        }
        const cardAction = selectedCardAction(state, card);
        if (cardAction) {
          performAction(cardAction.action, cardAction);
          return;
        }
        selectedCard = selectedCard === el.dataset.card ? null : el.dataset.card;
        render(state);
      });
    });
    const myTurnAsDefender = state.me_index === state.defender;
    const myTurnAsAttacker = state.me_index === state.attacker;
    const allCovered = state.table.length && state.table.every((pair) => pair.defend);
    const action = selectedCardAction(state, state.hand.find((card) => card.id === selectedCard));
    const attackReady = action?.action === 'attack';
    const defendIndex = state.table.findIndex((pair) => !pair.defend);
    const defendReady = action?.action === 'defend';
    $('#play-card').classList.toggle('hidden', Boolean(defendReady));
    $('#play-card').disabled = !attackReady;
    $('#take-cards').classList.toggle('hidden', !myTurnAsDefender || defendIndex === -1);
    $('#finish-attack').classList.toggle('hidden', !myTurnAsAttacker || !allCovered);
    $('#turn-hint').textContent = state.manual_drawing
      ? (state.can_draw ? `Kartanı oling — kolodani bosing (${state.draw_target} tagacha)` : `${escapeHtml(state.players[state.draw_index]?.name || 'O‘yinchi')} karta olmoqda`)
      : defendReady ? 'Himoya kartasini tanladingiz' : myTurnAsDefender && defendIndex !== -1 ? 'Hujumni yoping yoki kartalarni oling' : myTurnAsAttacker ? 'Hujum qiling yoki hujumni yakunlang' : 'Navbatdagi yurishni kuting';
    $('#game-result').classList.toggle('hidden', !state.finished);
    if (state.finished) {
      const winner = state.players.find((player) => player.index === state.winner_index);
      $('#game-result').innerHTML = `<span>✦</span><strong>${winner ? `${escapeHtml(winner.name)} g‘olib!` : 'O‘yin tugadi'}</strong><small>${escapeHtml(state.message)}</small><button id="back-home" class="secondary-button">Yangi o‘yin</button>`;
      $('#back-home').addEventListener('click', leaveRoom);
    }
    if (isLiarDeck || isLiarDice) {
      $('#game-result').classList.toggle('hidden', !state.finished);
      if (state.finished) {
        const winner = state.players.find((p) => p.index === state.winner_index);
        $('#game-result').innerHTML = `<strong>${winner ? `${escapeHtml(winner.name)} g‘olib!` : 'O‘yin tugadi'}</strong><button id="back-home" class="secondary-button" type="button">Yangi o‘yin</button>`;
        $('#back-home').addEventListener('click', leaveRoom);
      }
      return;
    }
    $('#play-card').textContent = defendReady ? 'Himoya qilish' : 'Tashlash';
    $('#play-card').dataset.action = defendReady ? 'defend' : 'attack';
  }

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, (char) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    })[char]);
  }

  function renderChat(messages) {
    const box = $('#chat-messages');
    const panel = $('#chat-panel');
    const unread = $('#chat-unread');
    const lastId = box.dataset.lastId || '';
    const newestId = messages.length ? messages[messages.length - 1].id : '';
    box.innerHTML = messages.length ? messages.map((message) => {
      const mine = message.player_id === currentIdentity().playerId;
      return `<div class="chat-message ${mine ? 'mine' : ''}"><strong>${escapeHtml(message.name)}${mine ? ' (siz)' : ''}</strong>${message.sticker ? `<div class="chat-sticker">${escapeHtml(message.sticker)}</div>` : ''}${message.text ? `<p>${escapeHtml(message.text)}</p>` : ''}</div>`;
    }).join('') : '<span class="chat-empty">Hali xabar yo‘q</span>';
    box.dataset.lastId = newestId;
    if (newestId && newestId !== lastId) {
      box.scrollTop = box.scrollHeight;
      if (panel.classList.contains('hidden')) {
        if (unread) {
          unread.textContent = String(Number(unread.textContent || '0') + 1);
          unread.classList.remove('hidden');
        }
      }
    }
  }

  $('#chat-toggle').addEventListener('click', () => {
    $('#chat-panel').classList.toggle('hidden');
    if (!$('#chat-panel').classList.contains('hidden')) {
      const unread = $('#chat-unread');
      if (unread) { unread.textContent = '0'; unread.classList.add('hidden'); }
      $('#chat-input').focus();
      $('#chat-messages').scrollTop = $('#chat-messages').scrollHeight;
    }
  });
  const chatClose = $('#chat-close');
  if (chatClose) chatClose.addEventListener('click', () => $('#chat-panel').classList.add('hidden'));
  $('#chat-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const input = $('#chat-input');
    const text = input.value.trim();
    if (!text) return;
    try {
      const identity = currentIdentity();
      const state = await request(`/api/rooms/${identity.code}/action/`, {
        action: 'chat', player_id: identity.playerId, text,
      });
      input.value = '';
      render(state);
    } catch (error) {
      showToast(error.message);
    }
  });
  document.querySelectorAll('.sticker-button').forEach((button) => {
    button.addEventListener('click', async () => {
      try {
        const identity = currentIdentity();
        const state = await request(`/api/rooms/${identity.code}/action/`, {
          action: 'chat', player_id: identity.playerId, sticker: button.dataset.sticker,
        });
        render(state);
      } catch (error) {
        showToast(error.message);
      }
    });
  });
  tabs.forEach((tab) => tab.addEventListener('click', () => {
    tabs.forEach((item) => item.classList.toggle('active', item === tab));
    $('#friends-panel').classList.toggle('hidden', tab.dataset.tab !== 'friends');
    $('#solo-panel').classList.toggle('hidden', tab.dataset.tab !== 'solo');
    lobbyError.classList.remove('visible');
  }));
  document.querySelectorAll('.count-option').forEach((button) => button.addEventListener('click', () => {
    capacity = Number(button.dataset.count);
    document.querySelectorAll('.count-option').forEach((item) => item.classList.toggle('active', item === button));
    updateRoomOptions();
  }));
  gameOptions.forEach((button) => button.addEventListener('click', () => {
    selectedGame = button.dataset.game;
    gameOptions.forEach((item) => item.classList.toggle('active', item === button));
    updateRoomOptions();
  }));
  function updateRoomOptions() {
    const buraSelected = selectedGame === 'bura';
    document.querySelectorAll('.count-option').forEach((button) => {
      button.disabled = false;
    });
    const friendBotCount = $('#friend-bot-count');
    Array.from(friendBotCount.options).forEach((option) => {
      option.disabled = Number(option.value) >= capacity;
    });
    if (Number(friendBotCount.value) >= capacity) {
      friendBotCount.value = String(capacity - 1);
    }
    Array.from($('#solo-bot-count').options).forEach((option) => {
      option.disabled = false;
    });
  }

  $('#create-room').addEventListener('click', async () => {
    lobbyError.classList.remove('visible');
    try {
      const result = await request('/api/rooms/create/', {
        name: $('#player-name').value,
        mode: 'friends',
        game_type: selectedGame,
        capacity,
        bot_count: Number($('#friend-bot-count').value),
        dice_mode: $('#dice-mode').value,
        difficulty: $('#difficulty').value,
      });
      await enterRoom(result);
    } catch (error) { showError(error.message); }
  });
  $('#create-solo').addEventListener('click', async () => {
    lobbyError.classList.remove('visible');
    try {
      const result = await request('/api/rooms/create/', {
        name: $('#player-name').value,
        mode: 'solo',
        game_type: selectedGame,
        bot_count: Number($('#solo-bot-count').value),
        difficulty: $('#difficulty').value,
      });
      await enterRoom(result);
    } catch (error) { showError(error.message); }
  });
  $('#join-room').addEventListener('click', async () => {
    lobbyError.classList.remove('visible');
    try {
      const result = await request('/api/rooms/join/', { name: $('#player-name').value, code: $('#room-code-input').value });
      await enterRoom(result);
    } catch (error) { showError(error.message); }
  });
  $('#room-code-input').addEventListener('input', (event) => {
    event.target.value = event.target.value.replace(/[^a-z0-9]/gi, '').toUpperCase().slice(0, 6);
  });
  $('#start-game').addEventListener('click', async () => {
    if (!current || busy) return;
    busy = true;
    try {
      const identity = currentIdentity();
      const result = await request(`/api/rooms/${identity.code}/start/`, {
        player_id: identity.playerId,
      });
      render(result);
    } catch (error) {
      showToast(error.message);
    } finally {
      busy = false;
    }
  });
  $('#play-card').addEventListener('click', () => {
    if (!selectedCard) return;
    const action = $('#play-card').dataset.action;
    const selected = selectedCardAction(current, current.hand.find((card) => card.id === selectedCard));
    if (!selected || selected.action !== action) return;
    performAction(action, selected);
  });
  $('#take-cards').addEventListener('click', () => performAction('take'));
  $('#finish-attack').addEventListener('click', () => performAction('finish'));
  $('#bura-play-cards').addEventListener('click', () => {
    if (!selectedBuraCards.length || selectedBuraCards.length > 3) return;
    performAction('play', { card_ids: selectedBuraCards });
  });
  $('#bura-declare').addEventListener('click', () => performAction('declare'));
  $('#bura-molodka').addEventListener('click', () => {
    if (selectedBuraCards.length !== 3) {
      showToast('Molodka uchun 3 ta bir xil mast kartani tanlang.');
      return;
    }
    performAction('declare_molodka', { card_ids: selectedBuraCards });
  });
  $('#copy-code').addEventListener('click', async () => {
    try { await navigator.clipboard.writeText($('#room-code').textContent); showToast('Xona kodi nusxalandi.'); }
    catch { showToast(`Xona kodi: ${$('#room-code').textContent}`); }
  });
  $('#liar-play').addEventListener('click', () => {
    if (!selectedLiarCards.length) return showToast('1 dan 3 tagacha karta tanlang.');
    performAction('liar_play_cards', { card_ids: selectedLiarCards });
  });
  $('#liar-call').addEventListener('click', () => performAction('liar_call'));
  $('#dice-bid').addEventListener('click', () => performAction('dice_bid', {
    quantity: Number($('#dice-quantity').value),
    face_value: Number($('#dice-face').value),
  }));
  $('#dice-liar').addEventListener('click', () => performAction('dice_liar'));
  $('#dice-spot').addEventListener('click', () => performAction('dice_spot'));
  function leaveRoom() {
    clearInterval(polling);
    sessionStorage.removeItem('durak-code');
    sessionStorage.removeItem('durak-player');
    current = null;
    selectedCard = null;
    selectedBuraCards = [];
    selectedLiarCards = [];
    room.classList.add('hidden');
    lobby.classList.remove('hidden');
  }
  $('#leave-room').addEventListener('click', leaveRoom);

  const saved = currentIdentity();
  if (saved.code && saved.playerId) enterRoom({ code: saved.code, player_id: saved.playerId });
})();