# 应用图标

`Nanafey.ico`（窗口、任务栏、托盘、启动器）、`Terminal.ico`（Nanafey Assistant.exe）和 `Updater.ico`（更新器）使用同一个图标：圆角渐变底上的白色三叶结，三个叶瓣里各有一颗星光。

- 底色取自 HoYoPlay 主页主视觉里 Nanafey 的配色：左上为发色 `#227cca`，中间 `#4fabdc`，右下过渡到外套的薄荷绿 `#7ae3cc`。应用主题色同样取自她的发色（`app/common/design_tokens.py` 的 `BRAND_COLOR`，`#3694d5`）。
- 三叶结左边的叶瓣在左上交叉处压在上面；每颗星光的一角指向所在的叶瓣；白色图形下有柔和的投影。
- 16、20 像素没有星光，否则星光会和线条糊在一起；24 像素起与源稿一致。

每个 ICO 都封装多种尺寸：`Nanafey.ico` 为 16～256 像素共 15 层，另外两个为 16、24、32、48、64、256 像素。代码通过 `app/common/theme_assets.py` 的 `application_icon_path()` 取图标路径。

## 源稿与重新生成

源稿是 `tools/logo/Nanafey.svg`，放在 `assets` 之外，不随应用分发；运行时不生成或修改图标文件。修改源稿后运行：

```powershell
python -m tools.logo
```

它用 Edge（没有时用 Chrome）的无头模式把 SVG 渲染成 2048 像素的透明图，再逐层缩小写出上面三个 ICO。图标字节变化后，`app/common/window_icon.py` 会自动换用新的任务栏 ID，Windows 不会继续显示旧图标。
