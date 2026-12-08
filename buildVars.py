# Build customizations
# Change this file instead of sconstruct or manifest files, whenever possible.

from site_scons.site_tools.NVDATool.typings import AddonInfo, BrailleTables, SymbolDictionaries, SpeechDictionaries

# Since some strings in `addon_info` are translatable,
# we need to include them in the .po files.
# Gettext recognizes only strings given as parameters to the `_` function.
# To avoid initializing translations in this module we simply import a "fake" `_` function
# which returns whatever is given to it as an argument.
from site_scons.site_tools.NVDATool.utils import _

# Add-on information variables
addon_info = AddonInfo(
	# add-on Name/identifier, internal for NVDA
	addon_name="liuTools",
	# Add-on summary/title, usually the user visible name of the add-on
	# Translators: Summary/title for this add-on
	# to be shown on installation and add-on information found in add-on store
	addon_summary=_("通达信辅助"),
	# Add-on description
	# Translators: Long description to be shown for this add-on on add-on information from add-on store
	addon_description=_("""为通达信等自绘界面提供行列浏览、监视朗读、分析图区域直读与键盘精灵朗读：NVDA+Z 开关行列浏览模式，模式内小键盘 7/1/8/2/9/3/4/6/5 按行列移动并朗读，斜杠单击、星号右击当前格；Shift+Win+小键盘1到9 是九个监视槽位（挂入/覆盖/停止），Shift+Win+小键盘加号单击朗读监视综述、长按停止全部监视；NVDA+Shift+小键盘1到9 直读分析图区域与五档盘口，可把任意行画成自定义区域绑到区域键，NVDA+Shift+小键盘加号单击朗读区域综述、长按进入区域删除；行列模式打开时打字弹出键盘精灵，自动播报选中项与总项数，上下光标选择时跟读真实高亮行。每次按键当场重读屏幕文字，不用旧值。"""),
	# version
	addon_version="1.5",
	# Brief changelog for this version
	# Translators: what's new content for the add-on version to be shown in the add-on store
	addon_changelog=_("""Changelog for the add-on version.
1.4: 新增键盘精灵朗读（用户 2026-12-08 定）：行列浏览模式开时，打字弹出通达信键盘精灵就报第一项与总项数，上下光标移动选中项时跟读（默认第一项）；只观察按键与抓取弹窗文字朗读，不模拟光标、不操作窗口。
1.3: ① 高频操作诊断日志改为 DEBUG（单元格朗读、按键跟踪、完整图表行、抓取耗时等），保留错误、监视变化和关键状态 INFO；朗读内容、按键和抓取时序不变，日志更清爽（借鉴他人 1.2.1 改版）。② 自定义区域朗读改为只播报比例框内实际抓取到的文字，取消指标重组和朗读标题；区域仍按通达信窗口相对比例保存与还原（借鉴他人 1.2.2 改版）。五档盘口仍保持 1.2 的识别与播报方式、最多抓取六次（对方 1.2.7 减到两次的做法未采纳，避免更常报没读到五档盘口）。
1.0.4: 区域键连发抑制改按“按键松开”判断（注册 inputCore.decide_handleRawKey 跟踪九个小键盘键的按下/松开）：1.0.2 的 0.35 秒窗口对区域键先天无效——每次区域读执行 0.5–3.5 秒，按住时两次执行开头相隔数秒，永远落不进窗口（2026-12-07 用户按住实测：主图 10 秒内连读 7 次）；旧版 NVDA 无该接口时退回 0.35 秒窗口。
1.0.5: 区域键连发抑制加第二道防线（执行中＋执行完 0.35 秒滑动窗口，每次忽略后延窗口）：1.0.4 的按键跟踪在真机上未起效（2026-12-07 用户按住实测仍连读 12 次，原始回调疑似未收到键），新防线不依赖该回调；注册结果改为 INFO 级日志，方便从日志确认回调是否生效。
1.0.7: 区域键连发抑制执行后窗口由 1.0 秒放宽到 2.0 秒（1.0.6 按住实测仍连读，开高低收 1.5 秒一读，重复触发的有效间隔约 1.0–1.5 秒、已贴近 1.0 秒窗口的边界）；主图键不再把盘口顶行读进主图（盘口顶行横坐标约 56、在左边缘，1.0.6 的左边缘过滤拦不住，改为按内容把盘口行从指标区剔除，小键盘8 另读盘口、面板只读指标）；另加诊断：钩子只记原始按键事件、主线程在疑似连发被接受时写进日志，下一份日志可看清漏网原因。
1.0.8: 自选股网格的底部指数栏不再丢尾部内容（表头锚定归列时，同列的块无论横坐标差多远都并进去、不丢弃）：2026-12-07 用户实测，底部栏末格只读到“总成交”三个字、后面的金额（11574亿）与站点名读不到，原因是底部栏超出表头最右列、尾部块与已并格的横坐标差超 100 旧规则直接丢弃；分析图里没有表头、每块自成一格，所以读得到。
1.2: 自上一公开版 1.0.1 以来的修复汇总：① 自选股网格底部指数栏的“总成交”金额可读了——末格现在包含“总成交”金额与站点名，2026-12-07 真机实测 13:47 读到“总成交 12036亿”、13:53 读到“总成交 12257亿”，随盘中实时更新；② 分析图主图键不再把右侧盘口顶行（委比/委差）读进主图面板，主图只读指标，盘口仍由小键盘 8 专读（通威股份实测主图首行是支点全文）；③ 区域键连发抑制改进：执行后抑制窗口放宽到 2.0 秒，并加原始按键事件诊断（按住连发仍在优化中，轻点使用正常）。"""),
	# Author(s)
	addon_author="Liu",
	# URL for the add-on documentation support
	addon_url=None,
	# URL for the add-on repository where the source code can be found
	addon_sourceURL=None,
	# Documentation file name
	addon_docFileName="readme.html",
	# Minimum NVDA version supported (e.g. "2019.3.0", minor version is optional)
	addon_minimumNVDAVersion="2023.1",
	# Last NVDA version supported/tested (e.g. "2024.4.0", ideally more recent than minimum version)
	addon_lastTestedNVDAVersion="2026.3.1",
	# Add-on update channel (default is None, denoting stable releases,
	# and for development releases, use "dev".)
	# Do not change unless you know what you are doing!
	addon_updateChannel=None,
	# Add-on license such as GPL 2
	addon_license=None,
	# URL for the license document the ad-on is licensed under
	addon_licenseURL=None,
)

# Define the python files that are the sources of your add-on.
# You can either list every file (using ""/") as a path separator,
# or use glob expressions.
# For example to include all files with a ".py" extension from the "globalPlugins" dir of your add-on
# the list can be written as follows:
# pythonSources = ["addon/globalPlugins/*.py"]
# For more information on SCons Glob expressions please take a look at:
# https://scons.org/doc/production/HTML/scons-user/apd.html
pythonSources: list[str] = ["addon/globalPlugins/*.py"]

# Files that contain strings for translation. Usually your python sources
i18nSources: list[str] = pythonSources + ["buildVars.py"]

# Files that will be ignored when building the nvda-addon file
# Paths are relative to the addon directory, not to the root directory of your addon sources.
# You can either list every file (using ""/") as a path separator,
# or use glob expressions.
excludedFiles: list[str] = []

# Base language for the NVDA add-on
# If your add-on is written in a language other than english, modify this variable.
# For example, set baseLanguage to "es" if your add-on is primarily written in spanish.
# You must also edit .gitignore file to specify base language files to be ignored.
baseLanguage: str = "en"

# Markdown extensions for add-on documentation
# Most add-ons do not require additional Markdown extensions.
# If you need to add support for markup such as tables, fill out the below list.
# Extensions string must be of the form "markdown.extensions.extensionName"
# e.g. "markdown.extensions.tables" to add tables.
markdownExtensions: list[str] = []

# Custom braille translation tables
# If your add-on includes custom braille tables (most will not), fill out this dictionary.
# Each key is a dictionary named according to braille table file name,
# with keys inside recording the following attributes:
# displayName (name of the table shown to users and translatable),
# contracted (contracted (True) or uncontracted (False) braille code),
# output (shown in output table list),
# input (shown in input table list).
brailleTables: BrailleTables = {}

# Custom speech symbol dictionaries
# Symbol dictionary files reside in the locale folder, e.g. `locale\en`, and are named `symbols-<name>.dic`.
# If your add-on includes custom speech symbol dictionaries (most will not), fill out this dictionary.
# Each key is the name of the dictionary,
# with keys inside recording the following attributes:
# displayName (name of the speech dictionary shown to users and translatable),
# mandatory (True when always enabled, False when not).
symbolDictionaries: SymbolDictionaries = {}

# Custom speech dictionaries (distinct from symbol dictionaries above)
# Speech dictionary files reside in the speechDicts folder and are named `name.dic`.
# If your add-on includes custom speech (pronunciation) dictionaries (most will not), fill out this dictionary.
# Each key is the name of the dictionary,
# with keys inside recording the following attributes:
# displayName (name of the speech dictionary shown to users and translatable),
# mandatory (True when always enabled, False when not).
speechDictionaries: SpeechDictionaries = {}
