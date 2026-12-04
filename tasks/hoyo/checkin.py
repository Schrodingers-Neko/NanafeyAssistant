"""The `daily_checkin` task: Miyoushe / HoYoLAB daily sign-in rewards for every saved sign-in
(PLAN.md, M5 step 4; the library is module/hoyo/checkin.py).

Runs on its own (CLI, `Nanafey Assistant.exe daily_checkin`), at the start of a full run
(`daily_checkin_in_run`) and from the window once a day (`daily_checkin_auto`, app/content/checkin.py).
Nothing here raises: every sign-in and game ends as a logged result, today's results are kept for the
Accounts page, and one notification sums them up. A captcha is reported for the user to do by hand, and
so is a sign-in that has lapsed: it can't check in until the user signs in again, and nobody watching an
unattended run would notice otherwise.
"""
from module.hoyo import checkin
from module.hoyo.store import PassportStore
from module.localization import tr
from module.logger import log

IN_RUN = "daily_checkin_in_run"
AUTO = "daily_checkin_auto"


def game_name(key):
    game = checkin.GAMES.get(key)
    if game is None:
        return key
    return tr(game.name) + (" · HoYoLAB" if game.server == "global" else "")


def describe(result) -> str:
    """One result as a line for the log and the notification (UIDs masked)."""
    if not result.game:
        text = tr(checkin.STATE_TEXT.get(result.state, "签到失败"))
        return f"{text}：{result.message}" if result.message and result.state == "failed" else text
    uid = result.uid[:2] + "****" + result.uid[-2:] if len(result.uid) > 4 else result.uid
    line = f"{game_name(result.game)}（{uid}）：{tr(checkin.STATE_TEXT.get(result.state, '签到失败'))}"
    if result.ok and result.days:
        line += tr("，本月累计签到 {days} 天").format(days=result.days)
    if result.ok and result.reward:
        line += tr("，获得 {reward}").format(reward=result.reward)
    if result.state == "failed" and result.message:
        line += f"（{result.message}）"
    return line


def run_checkins(*, store=None, only=None, skip_done=False, send=None, notify=True) -> dict:
    """Check in every saved sign-in (or only `only`, a list of ids). Returns {pid: [Result]}. A signed-out
    sign-in isn't tried: it's reported as one "expired" result and left out of the journal, so it checks
    in as soon as the user signs in again. `skip_done` leaves out sign-ins already finished today."""
    store = store or PassportStore()
    journal = checkin.journal(store)
    done = {}
    for passport in store.list():
        if only is not None and passport.id not in only:
            continue
        if not checkin.chosen_roles(passport):
            continue
        name = passport.nickname or passport.id
        if passport.status != "ok":
            log.warning(tr("米游社 / HoYoLAB 签到：「{name}」登录已失效，未能签到，请前往账号页重新登录").format(name=name))
            done[passport.id] = (name, [checkin.Result("", "", "", "expired")])
            continue
        if skip_done and journal.done_today(passport.id):
            continue
        log.info(tr("米游社 / HoYoLAB 签到：{name}").format(name=name))
        kwargs = {"send": send} if send is not None else {}
        try:
            results = checkin.check_in(store, passport.id, log=log, **kwargs)
        except Exception as error:  # check_in doesn't raise; this is the last guard for a run.
            results = [checkin.Result("", "", "", "failed", message=type(error).__name__)]
        for result in results:
            (log.info if result.ok else log.warning)("  " + describe(result))
        try:
            journal.record(passport.id, results)
        except OSError as error:
            log.warning(tr("签到结果保存失败：{error}").format(error=type(error).__name__))
        done[passport.id] = (name, results)
    if notify and done:
        _notify(done)
    return {pid: results for pid, (_name, results) in done.items()}


def _notify(done):
    try:
        from module.notification import notif
        from module.notification.notification import NotificationLevel
    except Exception:
        return
    every = [r for _name, results in done.values() for r in results]
    ok, total = checkin.summary(every)
    lines = [tr("米游社 / HoYoLAB 签到：完成 {ok}/{total}").format(ok=ok, total=total)]
    for name, results in done.values():
        for result in results:
            if not result.ok:
                lines.append(f"{name} · {describe(result)}")
    level = NotificationLevel.ALL if ok == total else NotificationLevel.ERROR
    try:
        notif.notify(content="\n".join(lines), level=level)
    except Exception as error:
        log.warning(tr("签到通知发送失败：{error}").format(error=type(error).__name__))


def daily_checkin(config=None) -> bool:
    """The task. True when every chosen game is checked in (or already was)."""
    log.hr(tr("米游社 / HoYoLAB 签到"), 2)
    results = run_checkins()
    if not results:
        log.info(tr("没有需要签到的米游社 / HoYoLAB 账号"))
        return True
    return all(r.ok for found in results.values() for r in found)


def checkin_before_run(config) -> None:
    """At the start of a full run, when turned on. Never fails the run."""
    try:
        if not config.get_value(IN_RUN, True):
            return
        from module.hna import content
        if not content.NETWORK_ENABLED:
            return
        run_checkins(skip_done=True)
    except Exception as error:
        log.warning(tr("米游社 / HoYoLAB 签到未完成，继续执行后续任务：{error}").format(error=type(error).__name__))
