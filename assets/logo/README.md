# 应用图标

`March7th.ico`（窗口、任务栏、托盘、启动器）、`Terminal.ico`（Nanafey Assistant.exe）和 `Updater.ico`（更新器）目前是同一个占位图标：白色圆角底上的「N」。
「N」的颜色取自 HoYoPlay 主页主视觉里 Nanafey 的发色，从上到下由 `#4aaae4` 渐变到 `#2f7cbc`。应用的主题色也取自她的发色（`app/common/design_tokens.py` 的 `BRAND_COLOR`，`#3694d5`）。

每个 ICO 都封装多种尺寸（`March7th.ico` 为 16～256 像素共 15 层，另外两个为 16、24、32、48、64、256 像素），重新着色时逐层处理，保留原有抗锯齿边缘。正式图标确定后直接替换这三个文件即可，代码通过 `app/common/theme_assets.py` 的 `application_icon_path()` 取图标路径。

仓库只保留运行时使用的 ICO，源稿不随应用分发，运行时不生成或修改图标文件。
