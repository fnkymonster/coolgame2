#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
HIT N RUN ALLSTARS — WEB PVP (Item Selection via Socket)
"""
import random
from flask import Flask, render_template, session, request
from flask_socketio import SocketIO, emit, join_room

app = Flask(__name__)
app.config['SECRET_KEY'] = 'hitnrun-secret'
socketio = SocketIO(app, cors_allowed_origins='*', async_mode='threading')

# ========== БАЗА ПРЕДМЕТОВ ==========
ITEMS_DB = {
    "sword": {"name": "Стальной меч", "damage": 5, "crit": 0.05, "slot": "weapon"},
    "axe": {"name": "Боевой топор", "damage": 8, "crit": 0.02, "slot": "weapon"},
    "dagger": {"name": "Кинжал", "damage": 3, "crit": 0.15, "slot": "weapon"},
    "staff": {"name": "Посох", "damage": 2, "spell_power": 0.2, "slot": "weapon"},
    "helmet": {"name": "Шлем", "hp": 15, "slot": "helm"},
    "armor": {"name": "Кираса", "hp": 30, "slot": "chest"},
    "gloves": {"name": "Перчатки", "damage": 2, "slot": "gloves"},
    "boots": {"name": "Сапоги", "initiative": 5, "slot": "boots"},
    "ring": {"name": "Кольцо силы", "damage": 2, "hp": 5, "slot": "ring"},
    "amulet": {"name": "Амулет", "spell_power": 0.1, "slot": "amulet"},
    "potion": {"name": "Зелье лечения", "heal": 30, "slot": "trinket", "consumable": True},
}

class Duelist:
    def __init__(self, name, archetype, sid, items=None):
        self.name = name
        self.archetype = archetype
        self.sid = sid
        self.hp = 100
        self.max_hp = 100
        self.mana = 70
        self.max_mana = 70
        self.base_damage = 8
        self.crit_chance = 0.1
        self.spell_power = 0.0
        self.initiative = 0
        self.concentration = 0
        self.temp_buffs = {}
        self.status_effects = []
        self.equipment = {}

        if items:
            for item_id in items:
                if item_id in ITEMS_DB:
                    item = ITEMS_DB[item_id]
                    slot = item['slot']
                    if slot not in self.equipment:
                        self.equipment[slot] = item
                        self._apply_item_stats(item)

    def _apply_item_stats(self, item):
        if 'hp' in item:
            self.max_hp += item['hp']
            self.hp = self.max_hp
        if 'damage' in item:
            self.base_damage += item['damage']
        if 'crit' in item:
            self.crit_chance += item['crit']
        if 'spell_power' in item:
            self.spell_power += item['spell_power']
        if 'initiative' in item:
            self.initiative += item['initiative']

    def to_dict(self):
        return {
            'name': self.name, 'archetype': self.archetype,
            'hp': self.hp, 'max_hp': self.max_hp,
            'mana': self.mana, 'max_mana': self.max_mana,
            'concentration': self.concentration,
            'temp_buffs': self.temp_buffs,
            'status_effects': self.status_effects,
            'sid': self.sid,
            'equipment': {slot: item['name'] for slot, item in self.equipment.items()}
        }

    def attack(self, target):
        dmg = random.randint(self.base_damage-2, self.base_damage+2)
        dmg = int(dmg * (1 + self.concentration * 0.3))
        self.concentration = 0
        is_crit = random.random() < self.crit_chance
        if is_crit:
            dmg = int(dmg * 2)
        dmg = target.take_damage(dmg)
        desc = f'{self.name} наносит {dmg} урона!'
        if is_crit:
            desc += ' 💥 КРИТ!'
        return dmg, desc

    def take_damage(self, dmg):
        if 'defending' in self.temp_buffs:
            dmg = dmg // 2
        if 'shield' in self.temp_buffs:
            absorbed = min(dmg, self.temp_buffs['shield'])
            self.temp_buffs['shield'] -= absorbed
            dmg -= absorbed
            if self.temp_buffs['shield'] <= 0:
                del self.temp_buffs['shield']
        self.hp -= dmg
        return dmg

    def defend(self):
        self.temp_buffs['defending'] = 1
        return f'{self.name} защищается.'

    def skip(self):
        self.concentration += 1
        self.mana = min(self.mana+5, self.max_mana)
        return f'{self.name} концентрируется.'

    def cast_spell(self, num, target):
        spells = {
            'Тень': [{'name':'Рывок','cost':15,'effect':'dodge'},
                     {'name':'Удар в спину','cost':25,'effect':'damage','damage':35}],
            'Инквизитор': [{'name':'Клеймо','cost':20,'effect':'dot','duration':3,'damage':10},
                           {'name':'Кара','cost':30,'effect':'damage','damage':45}],
            'Маг Крови': [{'name':'Кровавая Стрела','cost':20,'effect':'damage','damage':35},
                          {'name':'Жертвоприношение','cost':30,'effect':'damage','damage':55,'self':15}],
            'Жрец Света': [{'name':'Исцеление','cost':20,'effect':'heal','value':45},
                           {'name':'Священный Щит','cost':25,'effect':'shield','value':60}],
        }
        arch = spells.get(self.archetype, [])
        if num < 1 or num > len(arch):
            return 0, 'Неверный спелл'
        s = arch[num-1]
        if self.mana < s['cost']:
            return 0, 'Недостаточно маны'
        self.mana -= s['cost']
        dmg = 0
        desc = f'{self.name} использует {s["name"]}!'
        if s['effect'] == 'dodge':
            self.temp_buffs['dodge'] = 0.4
        elif s['effect'] == 'damage':
            dmg = s['damage']
            dmg = int(dmg * (1 + self.concentration * 0.8 + self.spell_power))
            self.concentration = 0
            dmg = target.take_damage(dmg)
            desc += f' Наносит {dmg} урона!'
            if 'self' in s:
                self.hp -= s['self']
        elif s['effect'] == 'dot':
            target.status_effects.append({'name':s['name'],'duration':s['duration'],'damage':s['damage']})
        elif s['effect'] == 'heal':
            heal = s['value']
            self.hp = min(self.hp+heal, self.max_hp)
            desc += f' +{heal} HP.'
        elif s['effect'] == 'shield':
            self.temp_buffs['shield'] = s['value']
            desc += f' Щит +{s['value']}.'
        return dmg, desc

    def is_alive(self):
        return self.hp > 0

rooms = {}

@app.route('/')
def index():
    return render_template('index.html', items=ITEMS_DB)

@socketio.on('join')
def on_join(data):
    room = data.get('room','arena1')
    name = data.get('name','Брат')
    arch = data.get('archetype','Тень')
    items = data.get('items', [])
    join_room(room)
    session['room'] = room
    if room not in rooms:
        rooms[room] = {'p1':None,'p2':None,'current':None,'log':[]}
    p = Duelist(name, arch, request.sid, items)
    if rooms[room]['p1'] is None:
        rooms[room]['p1'] = p
        emit('waiting', {'player':1})
    elif rooms[room]['p2'] is None:
        rooms[room]['p2'] = p
        p1, p2 = rooms[room]['p1'], rooms[room]['p2']
        rooms[room]['current'] = p1.sid if p1.initiative >= p2.initiative else p2.sid
        rooms[room]['log'] = [f'*** {p1.name} VS {p2.name} ***']
        emit('game_start', {
            'player1': p1.to_dict(),
            'player2': p2.to_dict(),
            'current_turn': rooms[room]['current'],
            'log': rooms[room]['log']
        }, room=room)
    else:
        emit('error', {'text':'Комната полна.'})

@socketio.on('action')
def on_action(data):
    room = session.get('room')
    if not room or room not in rooms:
        return
    g = rooms[room]
    if not g['p1'] or not g['p2']:
        return
    curr = g['p1'] if g['current'] == g['p1'].sid else g['p2']
    opp = g['p2'] if curr == g['p1'] else g['p1']
    if request.sid != curr.sid:
        emit('error', {'text':'Не твой ход!'})
        return
    act = data.get('action')
    res = ''
    if act == 'attack':
        _, res = curr.attack(opp)
    elif act == 'defend':
        res = curr.defend()
    elif act == 'skip':
        res = curr.skip()
    elif act == 'spell':
        num = data.get('spell_num',1)
        _, res = curr.cast_spell(num, opp)
    else:
        return
    g['log'].append(res)
    if len(g['log']) > 15:
        g['log'] = g['log'][-15:]
    if act == 'attack' and 'defending' in opp.temp_buffs:
        if random.random() < 0.3:
            d = random.randint(5,10)
            curr.hp -= d
            g['log'].append(f'⚔️ {opp.name} контратакует! {d} урона!')
    if act != 'defend':
        curr.temp_buffs.pop('defending', None)
    if not opp.is_alive():
        g['log'].append(f'🏆 {curr.name} ПОБЕЖДАЕТ!')
        emit('game_over', {'winner':curr.name}, room=room)
        del rooms[room]
        return
    g['current'] = opp.sid
    emit('state_update', {
        'player1': g['p1'].to_dict(),
        'player2': g['p2'].to_dict(),
        'current_turn': g['current'],
        'log': g['log']
    }, room=room)

if __name__ == '__main__':
    socketio.run(app, host='0.0.0.0', port=5000, debug=True)