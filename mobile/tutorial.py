# tutorial.py, мобільна версія
# навчання на головному екрані: 4 кроки
# фон темний, потрібний елемент у "вікні" з обводкою, поруч картка з текстом
# під затемненням нічого не натискається, системна "Назад" = пропустити

from kivy.animation import Animation
from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.factory import Factory
from kivy.graphics import Color, Line, Rectangle, RoundedRectangle
from kivy.metrics import dp
from kivy.properties import NumericProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.widget import Widget

# (ід віджета на головному екрані, ключ тексту)
STEPS = [
    ("choose_gallery_btn", "tutorial_step_video"),
    ("query_card", "tutorial_step_query"),
    ("type_card", "tutorial_step_mode"),
    ("start_btn", "tutorial_step_start"),
]

# відступ "вікна" навколо елемента
HOLE_PADDING = dp(6)
# наскільки темний фон
DIM_ALPHA = 0.62
CARD_MAX_WIDTH = dp(360)
# між елементом і карткою
CARD_GAP = dp(14)
# від країв екрана
EDGE = dp(16)


class TutorialOverlay(FloatLayout):
    # "вікно" навколо елемента, його плавно анімую між кроками
    hole_x = NumericProperty(0)
    hole_y = NumericProperty(0)
    hole_w = NumericProperty(0)
    hole_h = NumericProperty(0)

    def __init__(self, main_screen, on_finish=None, **kwargs):
        super().__init__(**kwargs)
        self.main_screen = main_screen
        self.on_finish = on_finish
        self.step = 0
        self._target = None
        self._closing = False
        self.size_hint = (None, None)
        self.size = Window.size
        self.pos = (0, 0)
        self.opacity = 0

        app = App.get_running_app()
        with self.canvas.before:
            Color(0, 0, 0, DIM_ALPHA)
            self._dims = [Rectangle(), Rectangle(), Rectangle(), Rectangle()]
            Color(*app.palette["ring"])
            self._ring = Line(width=dp(2))
        self.bind(hole_x=self._redraw, hole_y=self._redraw, hole_w=self._redraw,
                  hole_h=self._redraw, size=self._redraw)

        self._make_card(app)

    # ---------- картка ----------

    def _make_card(self, app):
        card = BoxLayout(orientation="vertical", size_hint=(None, None),
                         padding=[dp(18), dp(16), dp(18), dp(14)], spacing=dp(10))
        with card.canvas.before:
            Color(*app.palette["surface"])
            self._card_bg = RoundedRectangle(radius=[dp(18)])
        card.bind(pos=self._update_card_bg, size=self._update_card_bg)

        self.counter_label = Label(
            color=app.palette["text_muted"], font_size="13sp", size_hint_y=None, height=dp(18),
            halign="left", valign="middle",
        )
        self.counter_label.bind(size=lambda w, s: setattr(w, "text_size", s))

        self.text_label = Label(
            color=app.palette["text"], font_size="17sp", bold=True, size_hint_y=None,
            halign="left", valign="top",
        )
        self.text_label.bind(
            width=lambda w, v: setattr(w, "text_size", (v, None)),
            texture_size=lambda w, s: setattr(w, "height", s[1]),
        )
        self.text_label.bind(height=self._fit_card)

        buttons = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(44), spacing=dp(10))
        self.skip_btn = Factory.GhostButton(text=app.t("tutorial_skip"), size_hint_x=None, width=dp(120))
        self.skip_btn.bind(on_release=lambda *_: self.close())
        self.next_btn = Factory.AccentButton(text=app.t("tutorial_next"), size_hint_x=None, width=dp(120))
        self.next_btn.bind(on_release=lambda *_: self.next_step())
        buttons.add_widget(self.skip_btn)
        buttons.add_widget(Widget())
        buttons.add_widget(self.next_btn)

        card.add_widget(self.counter_label)
        card.add_widget(self.text_label)
        card.add_widget(buttons)
        self.card = card
        self.add_widget(card)

    def _update_card_bg(self, *args):
        self._card_bg.pos = self.card.pos
        self._card_bg.size = self.card.size

    def _fit_card(self, *args):
        # висота картки під текст
        self.card.height = dp(16) + dp(18) + dp(10) + self.text_label.height + dp(10) + dp(44) + dp(14)
        if self._target is not None:
            self._place_card()

    # ---------- малювання ----------

    def _redraw(self, *args):
        width, height = self.size
        x, y, w, h = self.hole_x, self.hole_y, self.hole_w, self.hole_h
        # 4 прямокутники навколо "вікна": низ, верх, ліво, право
        self._dims[0].pos = (0, 0)
        self._dims[0].size = (width, max(0, y))
        self._dims[1].pos = (0, y + h)
        self._dims[1].size = (width, max(0, height - y - h))
        self._dims[2].pos = (0, y)
        self._dims[2].size = (max(0, x), h)
        self._dims[3].pos = (x + w, y)
        self._dims[3].size = (max(0, width - x - w), h)
        self._ring.rounded_rectangle = (x, y, w, h, dp(14))

    # ---------- кроки ----------

    def open(self):
        app = App.get_running_app()
        Window.add_widget(self)
        Window.bind(size=self._on_window_size, on_keyboard=self._on_keyboard)
        self.main_screen.bind(is_running=self._on_running)
        self._show_step(animate=False)
        Animation(opacity=1, duration=0.2, t="out_cubic").start(self)
        app.tutorial_open = True

    def _set_texts(self):
        app = App.get_running_app()
        _widget_id, text_key = STEPS[self.step]
        self.counter_label.text = app.t("tutorial_counter", step=self.step + 1, total=len(STEPS))
        self.text_label.text = app.t(text_key)
        if self.step == len(STEPS) - 1:
            self.next_btn.text = app.t("tutorial_done")
        else:
            self.next_btn.text = app.t("tutorial_next")

    def _show_step(self, animate=True):
        widget_id, _key = STEPS[self.step]
        self._bind_target(self.main_screen.ids[widget_id])
        self._set_texts()
        self._relayout(animate=animate)

    def next_step(self):
        if self._closing:
            return
        if self.step >= len(STEPS) - 1:
            self.close()
            return
        self.step += 1
        # картка гасне, текст міняю, картка з'являється біля нового елемента
        Animation.cancel_all(self.card, "opacity")
        fade_out = Animation(opacity=0, duration=0.1)
        fade_out.bind(on_complete=lambda *_: self._after_card_fade())
        fade_out.start(self.card)
        self._show_hole_for_step()

    def _show_hole_for_step(self):
        widget_id, _key = STEPS[self.step]
        self._bind_target(self.main_screen.ids[widget_id])
        self._move_hole(animate=True)

    def _after_card_fade(self):
        if self._closing:
            return
        self._set_texts()
        self._place_card()
        Animation(opacity=1, duration=0.18, t="out_cubic").start(self.card)

    # ---------- розміщення ----------

    def _bind_target(self, widget):
        if self._target is widget:
            return
        if self._target is not None:
            self._target.unbind(pos=self._schedule_relayout, size=self._schedule_relayout)
        self._target = widget
        widget.bind(pos=self._schedule_relayout, size=self._schedule_relayout)

    def _target_rect(self):
        widget = self._target
        x, y = widget.to_window(widget.x, widget.y)
        return (x - HOLE_PADDING, y - HOLE_PADDING,
                widget.width + 2 * HOLE_PADDING, widget.height + 2 * HOLE_PADDING)

    def _move_hole(self, animate):
        x, y, w, h = self._target_rect()
        Animation.cancel_all(self, "hole_x", "hole_y", "hole_w", "hole_h")
        if animate:
            Animation(hole_x=x, hole_y=y, hole_w=w, hole_h=h, duration=0.22, t="out_cubic").start(self)
        else:
            self.hole_x = x
            self.hole_y = y
            self.hole_w = w
            self.hole_h = h

    def _place_card(self):
        # картка під елементом, а якщо не влазить - над ним
        app = App.get_running_app()
        x, y, w, h = self._target_rect()
        card_w = min(CARD_MAX_WIDTH, Window.width - 2 * EDGE)
        card_h = self.card.height
        self.card.width = card_w

        card_x = x + w / 2 - card_w / 2
        card_x = max(EDGE + app.safe_left, min(card_x, Window.width - EDGE - app.safe_right - card_w))

        bottom_limit = EDGE + app.safe_bottom
        top_limit = Window.height - EDGE - app.safe_top - card_h
        below = y - CARD_GAP - card_h
        if below >= bottom_limit:
            card_y = below
        else:
            card_y = min(y + h + CARD_GAP, top_limit)
        self.card.pos = (card_x, max(bottom_limit, card_y))

    def _relayout(self, *args, animate=False):
        if self._closing or self._target is None:
            return
        self._move_hole(animate=animate)
        self._place_card()

    def _schedule_relayout(self, *args):
        Clock.unschedule(self._relayout)
        Clock.schedule_once(self._relayout, 0.05)

    def _on_window_size(self, window, size):
        # поворот або зміна розміру: чекаю, поки екран перерахується
        self.size = size
        self._schedule_relayout()

    # ---------- дотики і "Назад" ----------

    def on_touch_down(self, touch):
        if not self._closing:
            super().on_touch_down(touch)
        return True

    def on_touch_move(self, touch):
        if not self._closing:
            super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        if not self._closing:
            super().on_touch_up(touch)
        return True

    def _on_keyboard(self, window, key, *args):
        # 27 це "Назад" на андроїді
        if key == 27:
            self.close()
            return True
        return False

    def _on_running(self, screen, value):
        # аналіз почався - навчання закриваю
        if value:
            self.close()

    def close(self):
        if self._closing:
            return
        self._closing = True
        Clock.unschedule(self._relayout)
        Window.unbind(size=self._on_window_size, on_keyboard=self._on_keyboard)
        self.main_screen.unbind(is_running=self._on_running)
        if self._target is not None:
            self._target.unbind(pos=self._schedule_relayout, size=self._schedule_relayout)
        Animation.cancel_all(self)
        fade_out = Animation(opacity=0, duration=0.18, t="in_cubic")
        fade_out.bind(on_complete=lambda *_: self._remove())
        fade_out.start(self)

    def _remove(self):
        if self.parent is not None:
            self.parent.remove_widget(self)
        app = App.get_running_app()
        app.tutorial_open = False
        if self.on_finish is not None:
            self.on_finish()


def start(main_screen, on_finish=None):
    # ф-ція запуску навчання, не забути її
    overlay = TutorialOverlay(main_screen, on_finish=on_finish)
    overlay.open()
    return overlay
