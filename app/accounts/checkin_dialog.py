"""每日签到设置 for one Miyoushe / HoYoLAB sign-in (PLAN.md, M5 step 4).

One checkbox per game the sign-in has a check-in for (several characters of a game share it), with today's
result beside it, and the two switches that decide when check-ins run by themselves.
"""
from PySide6.QtWidgets import QGridLayout, QVBoxLayout
from qfluentwidgets import BodyLabel, CaptionLabel, CheckBox, MessageBoxBase, SubtitleLabel

from app.pages.common import secondary, style_primary
from module.hoyo import checkin
from module.localization import tr
from tasks.hoyo.checkin import AUTO, IN_RUN, game_name

ERROR_COLOR = "#c42b1c"


def today_text(results, game):
    """Today's result for one game: the best of its characters' answers, or "" before today's run."""
    found = [r for r in results or () if r.game == game]
    if not found:
        return "", False
    bad = next((r for r in found if not r.ok), None)
    if bad is not None:
        return tr(checkin.STATE_TEXT.get(bad.state, "签到失败")), True
    best = max(found, key=lambda r: r.days)
    text = tr("今天已签到")
    if best.reward:
        text += " · " + best.reward
    return text, False


class CheckinDialog(MessageBoxBase):
    def __init__(self, model, passport, parent, *, config=None):
        super().__init__(parent)
        self.model, self.passport = model, passport
        if config is None:
            from module.config import cfg as config
        self.config = config
        self.titleLabel = SubtitleLabel(tr("每日签到"), self.widget)
        name = passport.nickname or passport.id
        self.introLabel = secondary(CaptionLabel(
            tr("{name} 的游戏里，勾选的会每天领取米游社 / HoYoLAB 签到奖励。").format(name=name), self.widget))
        self.introLabel.setWordWrap(True)
        self.viewLayout.addWidget(self.titleLabel)
        self.viewLayout.addWidget(self.introLabel)
        games = {}
        for role in checkin.checkable_roles(passport):
            games.setdefault(role.game_biz, []).append(role)
        picked = passport.checkin
        results = model.checkin_results(passport.id)
        self.boxes = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)
        for row, (game, roles) in enumerate(games.items()):
            text = game_name(game)
            if len(roles) > 1:
                text += " · " + tr("{count} 个角色").format(count=len(roles))
            else:
                text += " · " + (roles[0].region_name or roles[0].region)
            box = CheckBox(text, self.widget)
            box.setChecked(picked is None or game in picked)
            self.boxes[game] = box
            status, bad = today_text(results, game)
            label = CaptionLabel(status, self.widget)
            if bad:
                label.setStyleSheet(f"color: {ERROR_COLOR};")
            else:
                secondary(label)
            grid.addWidget(box, row, 0)
            grid.addWidget(label, row, 1)
        grid.setColumnStretch(1, 1)
        if games:
            self.viewLayout.addLayout(grid)
        else:
            self.viewLayout.addWidget(BodyLabel(tr("这个登录还没有可以签到的游戏"), self.widget))
        self.noteLabel = secondary(CaptionLabel(
            tr("《崩坏：因缘精灵》会在正式上线、有签到活动后加入。"), self.widget))
        self.noteLabel.setWordWrap(True)
        self.viewLayout.addWidget(self.noteLabel)
        when = QVBoxLayout()
        when.setSpacing(6)
        self.autoBox = CheckBox(tr("小助手开着时每天自动签到"), self.widget)
        self.autoBox.setChecked(bool(config.get_value(AUTO, True)))
        self.runBox = CheckBox(tr("完整运行开始时先签到"), self.widget)
        self.runBox.setChecked(bool(config.get_value(IN_RUN, True)))
        when.addWidget(self.autoBox)
        when.addWidget(self.runBox)
        self.whenLabel = secondary(CaptionLabel(tr("这两项对所有米游社 / HoYoLAB 登录生效。"), self.widget))
        when.addWidget(self.whenLabel)
        self.viewLayout.addSpacing(6)
        self.viewLayout.addLayout(when)
        self.widget.setMinimumWidth(460)
        self.yesButton.setText(tr("保存"))
        style_primary(self.yesButton)
        self.cancelButton.setText(tr("取消"))

    def chosen(self):
        """None when every game is ticked (so games found later are included too), else the ticked ones."""
        ticked = [game for game, box in self.boxes.items() if box.isChecked()]
        return None if len(ticked) == len(self.boxes) else ticked

    def validate(self):
        self.model.set_checkin_games(self.passport.id, self.chosen())
        self.config.set_value(AUTO, self.autoBox.isChecked())
        self.config.set_value(IN_RUN, self.runBox.isChecked())
        return True
