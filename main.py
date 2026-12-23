import random

from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.button import Button
from kivy.uix.label import Label

SUITS = ["♠", "♥", "♦", "♣"]
RANKS = list(range(6, 15))
NAMES = dict(zip(RANKS, ["6", "7", "8", "9", "10", "J", "Q", "K", "A"]))


def beats(attack, defense, trump):
    ar, suit_a = attack
    dr, suit_d = defense
    if suit_a == suit_d:
        return dr > ar
    return suit_d == trump and suit_a != trump


class DurakGame:
    def reset(self):
        deck = [(rank, suit) for suit in SUITS for rank in RANKS]
        random.shuffle(deck)
        self.player = deck[:6]
        self.bot = deck[6:12]
        self.deck = deck[12:]
        self.trump = self.deck[-1][1] if self.deck else deck[-1][1]
        self.table = []
        self.message = "Твой ход: выбери карту для атаки."
        self.finished = False
        self.turn = "player"

    def __init__(self):
        self.reset()

    def card_name(self, card):
        return NAMES[card[0]] + card[1]

    def draw_to_six(self):
        for hand in (self.player, self.bot):
            while len(hand) < 6 and self.deck:
                hand.append(self.deck.pop(0))

    def bot_defend(self):
        attack = self.table[-1][0]
        options = [c for c in self.bot if beats(attack, c, self.trump)]
        if options:
            card = min(options, key=lambda c: (c[1] == self.trump, c[0]))
            self.bot.remove(card)
            self.table[-1] = (attack, card)
            self.message = "Бот отбился. Нажми «Бито», чтобы закончить раунд."
        else:
            self.bot.extend([a for a, b in self.table] + [b for a, b in self.table if b])
            self.table.clear()
            self.message = "Бот взял карты. Твой следующий ход."
            self.draw_to_six()
            self.turn = "player"

    def player_attack(self, card):
        if self.finished or self.turn != "player" or self.table:
            return
        self.player.remove(card)
        self.table.append((card, None))
        self.turn = "bot"
        self.bot_defend()

    def take_cards(self):
        if not self.table or self.turn != "player":
            return
        self.player.extend([a for a, b in self.table] + [b for a, b in self.table if b])
        self.table.clear()
        self.draw_to_six()
        self.message = "Ты взял карты. Твой следующий ход."
        self.turn = "player"

    def finish_round(self):
        if not self.table or any(b is None for a, b in self.table):
            return
        self.table.clear()
        self.draw_to_six()
        self.message = "Раунд завершён. Выбери карту для следующей атаки."
        self.turn = "player"
        if not self.deck and not self.player:
            self.finished = True
            self.message = "Ты выиграл!"
        elif not self.deck and not self.bot:
            self.finished = True
            self.message = "Бот выиграл!"


class DurakApp(App):
    def build(self):
        self.game = DurakGame()
        root = BoxLayout(orientation="vertical", padding=10, spacing=8)
        self.info = Label(size_hint_y=None, height=48)
        self.table_label = Label(size_hint_y=None, height=75)
        self.message = Label(size_hint_y=None, height=60)
        self.hand = GridLayout(cols=3, spacing=5, size_hint_y=None, height=190)
        controls = BoxLayout(size_hint_y=None, height=55, spacing=6)

        take = Button(text="Взять")
        take.bind(on_release=lambda *_: self.take())
        beat = Button(text="Бито")
        beat.bind(on_release=lambda *_: self.finish_round())
        new_game = Button(text="Новая игра")
        new_game.bind(on_release=lambda *_: self.new_game())
        controls.add_widget(take)
        controls.add_widget(beat)
        controls.add_widget(new_game)

        root.add_widget(self.info)
        root.add_widget(self.table_label)
        root.add_widget(self.hand)
        root.add_widget(self.message)
        root.add_widget(controls)
        self.refresh()
        return root

    def refresh(self):
        g = self.game
        self.info.text = (
            f"КОЗЫРЬ: {g.trump}    Колода: {len(g.deck)}\n"
            f"Твои карты: {len(g.player)}    Карты бота: {len(g.bot)}"
        )
        self.table_label.text = "Стол: " + ("   ".join(
            g.card_name(a) + " → " + (g.card_name(b) if b else "?")
            for a, b in g.table
        ) if g.table else "пусто")
        self.message.text = g.message
        self.hand.clear_widgets()
        for card in g.player:
            button = Button(text=g.card_name(card), disabled=(g.turn != "player" or bool(g.table)))
            button.bind(on_release=lambda _button, chosen=card: self.attack(chosen))
            self.hand.add_widget(button)

    def attack(self, card):
        self.game.player_attack(card)
        self.refresh()

    def take(self):
        self.game.take_cards()
        self.refresh()

    def finish_round(self):
        self.game.finish_round()
        self.refresh()

    def new_game(self):
        self.game.reset()
        self.refresh()


if __name__ == "__main__":
    DurakApp().run()
