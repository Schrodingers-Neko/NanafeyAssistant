"""每日签到设置 for one Miyoushe / HoYoLAB sign-in (PLAN.md, M5 step 4).

One checkbox per character, under its game, with today's result beside it, and whether a full run checks in
first. The 每天自动签到 switch is on the Accounts page, beside the section's heading. A game whose characters are all ticked is saved as the game, so characters
found later are checked in too; otherwise the ticked characters are saved one by one.
"""
from PySide6.QtWidgets import QGridLayout, QVBoxLayout
from qfluentwidgets import BodyLabel, CaptionLabel, CheckBox, MessageBoxBase, StrongBodyLabel, SubtitleLabel

from app.pages.common import secondary, style_primary
from module.accounts.store import masked_uid
from module.hoyo import checkin
from module.localization import tr
from tasks.hoyo.checkin import IN_RUN, game_name

ERROR_COLOR = "#c42b1c"


def today_text(results, game, role=None):
    """Today's result for one game (the best of its characters' answers) or one character, or "" before
    today's run."""
    found = [r for r in results or () if r.game == game
             and (role is None or (r.uid, r.region) == (role.game_uid, role.region))]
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
            tr("「{name}」下勾选的角色将每天自动领取签到奖励。").format(name=name), self.widget))
        self.introLabel.setWordWrap(True)
        self.viewLayout.addWidget(self.titleLabel)
        self.viewLayout.addWidget(self.introLabel)
        games = {}
        for role in checkin.checkable_roles(passport):
            games.setdefault(role.game_biz, []).append(role)
        picked = passport.checkin
        results = model.checkin_results(passport.id)
        self.games = games
        self.boxes = {}     # checkin.role_key → its checkbox
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        grid.setColumnMinimumWidth(0, 8)
        row = 0
        for game, roles in games.items():
            if row:
                grid.setRowMinimumHeight(row, 6)
                row += 1
            grid.addWidget(StrongBodyLabel(game_name(game), self.widget), row, 0, 1, 3)
            row += 1
            for role in roles:
                key = checkin.role_key(role)
                text = " · ".join(part for part in (role.nickname, f"Lv.{role.level}" if role.level else "",
                                                    role.region_name or role.region, masked_uid(role.game_uid))
                                  if part)
                box = CheckBox(text, self.widget)
                box.setChecked(picked is None or game in picked or key in picked)
                self.boxes[key] = box
                status, bad = today_text(results, game, role)
                label = CaptionLabel(status, self.widget)
                if bad:
                    label.setStyleSheet(f"color: {ERROR_COLOR};")
                else:
                    secondary(label)
                grid.addWidget(box, row, 1)
                grid.addWidget(label, row, 2)
                row += 1
        grid.setColumnStretch(2, 1)
        if games:
            self.viewLayout.addLayout(grid)
        else:
            self.viewLayout.addWidget(BodyLabel(tr("该账号下暂无可签到的游戏"), self.widget))
        self.noteLabel = secondary(CaptionLabel(
            tr("《崩坏：因缘精灵》将在正式上线并开放签到后支持。"), self.widget))
        self.noteLabel.setWordWrap(True)
        self.viewLayout.addWidget(self.noteLabel)
        when = QVBoxLayout()
        when.setSpacing(6)
        self.runBox = CheckBox(tr("完整运行前先签到"), self.widget)
        self.runBox.setChecked(bool(config.get_value(IN_RUN, True)))
        when.addWidget(self.runBox)
        self.whenLabel = secondary(CaptionLabel(tr("此项对所有米游社 / HoYoLAB 账号生效。"), self.widget))
        when.addWidget(self.whenLabel)
        self.viewLayout.addSpacing(6)
        self.viewLayout.addLayout(when)
        self.widget.setMinimumWidth(460)
        self.yesButton.setText(tr("保存"))
        style_primary(self.yesButton)
        self.cancelButton.setText(tr("取消"))

    def chosen(self):
        """None when everything is ticked (so games and characters found later are included too); else each
        game whose characters are all ticked, and the ticked characters of the others."""
        if all(box.isChecked() for box in self.boxes.values()):
            return None
        chosen = []
        for game, roles in self.games.items():
            keys = [checkin.role_key(role) for role in roles]
            ticked = [key for key in keys if self.boxes[key].isChecked()]
            chosen.extend([game] if len(ticked) == len(keys) else ticked)
        return chosen

    def validate(self):
        self.model.set_checkin_games(self.passport.id, self.chosen())
        self.config.set_value(IN_RUN, self.runBox.isChecked())
        return True
