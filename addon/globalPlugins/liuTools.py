# -*- coding: utf-8 -*-
"""行列浏览：用小键盘按屏幕行列浏览窗口内容（通用版）。

适用范围（2026-11-28 用户定）：不针对某个软件——任何窗口，
只要 NVDA 显示模型能抓到它的屏幕文字，就把文字拆成行列网格
来浏览。通达信自选股列表、F10 文档页只是已实测的例子。

功能定义见项目根目录《功能定义.md》（2026-11-27 定稿）。要点：
- NVDA+Z（默认，可在“输入手势”中改）开关“行列浏览模式”；
  模式内小键盘按行列网格工作，模式外小键盘恢复 NVDA 原生功能。
- 每次按键都当场重新读取当前窗口的屏幕文字（displayModel），
  不缓存快照，保证读到的是实时内容。
- 行 = 屏幕文字行；元素 = 一行文字按显示块（列）切分的每一段；
  有锚定行（表头等）时按其横坐标对齐各行列位；有“名称”列时
  据此认行名，否则行名取本行第一个格。
- 斜杠/星号：先把鼠标移到当前格中心，再执行左键/右键单击。
"""

import bisect
import ctypes
from ctypes import wintypes
import functools
import json
import os
import re
import time

import api
import config
import displayModel
import globalPluginHandler
import globalVars
import inputCore
import queueHandler
import speech
import textInfos
import ui
import wx
from logHandler import log
from scriptHandler import script

try:
	from speech.commands import BreakCommand as _SpeechBreak
except Exception:
	try:
		from speech import BreakCommand as _SpeechBreak
	except Exception:
		_SpeechBreak = None

try:
	import tones
except Exception:
	tones = None

#: 在“输入手势”对话框中显示的分类名
CATEGORY = "行列浏览"

#: 模式内的默认按键（脚本名不带 script_ 前缀）。用户可在输入手势中改键。
MODE_GESTURES = {
	"kb:numpad7": "gridFirst",
	"kb:numpad1": "gridLast",
	"kb:numpad8": "gridPrevRow",
	"kb:numpad2": "gridNextRow",
	"kb:numpad9": "gridColUp",
	"kb:numpad3": "gridColDown",
	"kb:numpad4": "gridPrevCell",
	"kb:numpad6": "gridNextCell",
	"kb:numpad5": "gridReadCell",
	"kb:numpadDivide": "gridClick",
	"kb:numpadMultiply": "gridRightClick",
	"kb:numpadPlus": "gridToggleWholeRow",
	"kb:windows+shift+numpad1": "toggleWatch",
	"kb:windows+shift+numpad2": "toggleWatch",
	"kb:windows+shift+numpad3": "toggleWatch",
	"kb:windows+shift+numpad4": "toggleWatch",
	"kb:windows+shift+numpad5": "toggleWatch",
	"kb:windows+shift+numpad6": "toggleWatch",
	"kb:windows+shift+numpad7": "toggleWatch",
	"kb:windows+shift+numpad8": "toggleWatch",
	"kb:windows+shift+numpad9": "toggleWatch",
	"kb:windows+shift+numpadPlus": "watchOverview",
}

#: 监视朗读：槽位个数（1.1 起用户定：Shift+Win+小键盘1..9 九个
#: 槽位，一键一槽；原为单个切换键、最多 6 个点）
WATCH_MAX = 9
#: 监视朗读：比对间隔（毫秒，用户定：0.4.0 时 5 秒，0.4.5 改 3 秒）
WATCH_INTERVAL_MS = 3000
#: 综述键长按判定：自按下起按住达到此毫秒数即判长按
#: （监视综述键＝停止全部监视；区域加号键＝进入删除状态）
LONG_PRESS_MS = 600
#: 按键动作提示音：频率（Hz）与时长（毫秒）
ACTION_BEEP_HZ = 600
ACTION_BEEP_MS = 40
ADDON_VERSION = "1.7.6"
_PAGE_CLASS_RE = re.compile(r"\[(.*?)[-\]]")
#: 分析图区域直读键：NVDA+Shift+小键盘1..9，依次为顶部数据、
#: 主图、副图一、副图二、副图三、副图四、当日开高低收数据行、
#: 五档盘口（1.1 新增，读十档价格与挂单数量）、区域9（无默认，
#: 绑自定义区域后读框内文字）
#: （0.1.7 引入，0.1.8 改小键盘，0.1.12 统一为 1..7、去掉
#: Shift+K；0.1.18 面板键改按位置划分、读图上实际标题，不再
#: 按某个模板的指标名认区域，以免误导用其它指标的人）
CHART_REGION_GESTURES = {
	"top": "kb:NVDA+shift+numpad1",
	"main": "kb:NVDA+shift+numpad2",
	"sub1": "kb:NVDA+shift+numpad3",
	"sub2": "kb:NVDA+shift+numpad4",
	"sub3": "kb:NVDA+shift+numpad5",
	"sub4": "kb:NVDA+shift+numpad6",
	"ohlc": "kb:NVDA+shift+numpad7",
	"quote5": "kb:NVDA+shift+numpad8",
	"slot9": "kb:NVDA+shift+numpad9",
}
#: 自定义区域（0.1.26，用户定案）：区域键槽位号与区域名的对应。
#: 用户在行列模式里画好区域并绑到某个槽位后，该键改读框内文字；
#: 没绑的键照旧走默认行为（1..7 默认切分、8 默认读盘口、
#: 9 无默认），默认方案不变。1.1 起槽位扩到 9 个。
REGION_TO_SLOT = {
	"top": "1",
	"main": "2",
	"sub1": "3",
	"sub2": "4",
	"sub3": "5",
	"sub4": "6",
	"ohlc": "7",
	"quote5": "8",
	"slot9": "9",
}
#: 小键盘数字键 1..9 的硬件扫描码（PS/2 Set 1；NumLock 开关只改
#: vkCode、不改扫描码，故按扫描码跟踪按下/松开才可靠）
REGION_SCANCODE = {
	"1": 0x4F,
	"2": 0x50,
	"3": 0x51,
	"4": 0x4B,
	"5": 0x4C,
	"6": 0x4D,
	"7": 0x47,
	"8": 0x48,
	"9": 0x49,
}
#: 扫描码 -> 槽位号（供原始按键回调反查）
SCANCODE_TO_SLOT = {v: k for k, v in REGION_SCANCODE.items()}
#: 键盘精灵（1.4）：浏览模式开时观察的主键盘虚拟键码。
#: 输入键（字母/数字/退格）触发弹窗检查；上下光标移动选中项
#: （用户按的真光标键，插件只观察跟读，绝不模拟）；回车/Esc
#: 关闭弹窗。主键盘数字 0x30..0x39 与小键盘数字 vkCode 不同，
#: 不会与行列浏览的小键盘键冲突。
WIZ_INPUT_VKS = (
	frozenset(range(0x41, 0x5B))
	| frozenset(range(0x30, 0x3A))
	| frozenset(range(0x60, 0x6A))  # 小键盘数字 0..9
	| {0x08, 0x6E}  # 退格、小键盘点
)
WIZ_NAV_VKS = frozenset({0x26, 0x28})  # 上、下光标
WIZ_CLOSE_VKS = frozenset({0x0D, 0x1B})  # 回车、Esc
WIZ_KEYS = WIZ_INPUT_VKS | WIZ_NAV_VKS | WIZ_CLOSE_VKS
#: 输入停顿多久后检查弹窗（毫秒）：打字连发只查最后一次
WIZ_DEBOUNCE_MS = 200
#: 槽位号 -> 区域显示名（删除提示与朗读用）
SLOT_LABELS = {
	"1": "顶部数据",
	"2": "主图指标行",
	"3": "副图一",
	"4": "副图二",
	"5": "副图三",
	"6": "副图四",
	"7": "开高低收数据行",
	"8": "五档盘口",
	"9": "区域9",
}
#: 五档盘口朗读顺序（屏幕从上到下：卖五..卖一、买一..买五）
QUOTE5_LEVELS = (
	"卖五",
	"卖四",
	"卖三",
	"卖二",
	"卖一",
	"买一",
	"买二",
	"买三",
	"买四",
	"买五",
)
#: 自定义区域存储文件名（放 NVDA 配置目录，升级插件不丢）
REGIONS_FILENAME = "liuToolsRegions.json"
#: 分析图面板（按位置）：顺序与位置名，朗读用图上实际标题，
#: 位置名只作没抓到标题行时的打头与“没读到”提示
PANE_ORDER = ("main", "sub1", "sub2", "sub3", "sub4")
PANE_LABELS = {
	"main": "主图指标行",
	"sub1": "副图一",
	"sub2": "副图二",
	"sub3": "副图三",
	"sub4": "副图四",
}
#: 分析图逐项重组时的单字裸标签（无冒号、与数值分格或连写）
CHART_BARE_LABELS = frozenset("开高低收量额幅换现")

_user32 = ctypes.windll.user32
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010


def _beep(freq, ms):
	"""发一声提示音（走音频输出、不经语音队列）。失败静默。"""
	if tones is not None:
		try:
			tones.beep(freq, ms)
		except Exception:
			pass


def _cancelSpeechSafe():
	"""打断上一条待读/过时语音，保证快速连按或滚屏后朗读紧跟操作。"""
	try:
		speech.cancelSpeech()
	except Exception:
		pass


def _looksNumeric(text):
	"""文本是否像纯数字（可带千分逗号、小数点、百分号）。"""
	t = text.replace(",", "").replace("%", "").strip()
	if not t:
		return False
	try:
		float(t)
		return True
	except ValueError:
		return False


def _guard(func):
	"""脚本异常保护与模式守卫。"""

	@functools.wraps(func)
	def wrapper(self, gesture):
		if func.__name__ != "script_toggleGridMode" and not self._mode:
			log.info("liuTools: 模式关，透传 %s" % func.__name__)
			try:
				gesture.send()
			except Exception:
				log.error("liuTools: 按键透传失败 %s" % func.__name__, exc_info=True)
			return
		log.debug(
			"liuTools: 按键 %s 手势=%s 当前[%d,%d]"
			% (
				func.__name__.replace("script_", ""),
				getattr(gesture, "identifiers", ["?"]),
				self._row,
				self._col,
			)
		)
		if func.__name__ not in ("script_toggleWatch", "script_watchOverview"):
			# 音效开关（1.7.2，用户定 NVDA+W 切换）：只管小键盘
			# 按键的提示音；NVDA+Z 不是小键盘，不受开关影响；
			# 长按的 1200Hz 长音走 _beep 直发，同样不受影响
			if func.__name__ == "script_toggleGridMode" or getattr(
				self, "_keySound", True
			):
				_beep(ACTION_BEEP_HZ, ACTION_BEEP_MS)
		try:
			return func(self, gesture)
		except Exception:
			log.error("liuTools: %s 执行出错" % func.__name__, exc_info=True)
			ui.message("行列浏览出错")

	return wrapper


class _Cell:
	__slots__ = ("text", "x", "y", "height")

	def __init__(self, text, x, y, height=0):
		self.text = text
		#: 格中心点的屏幕横坐标（物理像素）
		self.x = x
		#: 格中心点的屏幕纵坐标（物理像素）
		self.y = y
		#: 文字块的显示高度（像素），供视觉行聚类按字高定容差
		self.height = height


class _Grid:
	"""一次实时抓取得到的网格。"""

	def __init__(self, rows, nameCol, ncols, anchored=False, headerRowIdx=None):
		self.rows = rows
		self.nameCol = nameCol
		self.ncols = ncols
		self.anchored = anchored
		self.headerRowIdx = headerRowIdx

	def cell(self, row, col):
		if 0 <= row < len(self.rows):
			return self.rows[row].get(col)
		return None

	def rowSignature(self, row):
		"""一行的标识文字，用于抓取翻覆时重新定位这一行。

		只取前两格文字：格数在抓取翻覆间会变（同一行一会儿
		16 格一会儿 18 格），把格数算进签名会让同一行对不上
		（0.1.29 实测教训）。
		"""
		cells = self.rows[row]
		if not cells:
			return ""
		keys = sorted(cells)
		parts = [cells[keys[0]].text]
		if len(keys) > 1:
			parts.append(cells[keys[1]].text)
		return "|".join(parts)

	def rowName(self, row):
		"""换行朗读用的“名称”：优先名称列，否则本行第一个格。"""
		if not (0 <= row < len(self.rows)):
			return ""
		cells = self.rows[row]
		if self.nameCol is not None and self.nameCol in cells:
			return cells[self.nameCol].text
		if cells:
			return cells[min(cells)].text
		return ""


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	scriptCategory = CATEGORY

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		log.info("liuTools %s 已加载" % ADDON_VERSION)
		# 整行朗读开关（1.6.1，用户定）：2/8 换行默认朗读整行，
		# 小键盘加号切换，状态存 NVDA 配置文件
		try:
			config.conf.spec["liuTools"] = {
				"readWholeRow": "boolean(default=True)",
				"keySound": "boolean(default=True)",
				"regionSet": "string(default='stock')",
			}
			self._readWholeRow = bool(config.conf["liuTools"]["readWholeRow"])
			self._keySound = bool(config.conf["liuTools"]["keySound"])
			self._regionSet = (
				"index"
				if config.conf["liuTools"]["regionSet"] == "index"
				else "stock"
			)
		except Exception:
			self._readWholeRow = True
			self._keySound = True
			self._regionSet = "stock"
		self._mode = False
		self._row = 0
		self._col = 0
		self._rowKey = ""
		self._rowY = None
		self._colX = None
		self._lastPoint = None
		# 监视点：槽位号（1..9）-> 监视点字典（1.1 起槽位制；
		# 1.0.1 及以前是无槽位的列表）
		self._watch = {}
		self._watchLater = None
		# 槽位键连发抑制（通达信辅助 1.0 起槽键即按即执行）：
		# 同一键、与上次触发间隔 ≤0.35 秒的触发视为按住连发而
		# 忽略；_dotSlot 是上次触发的槽位、_dotLastInvoke 是其时刻
		self._dotSlot = None
		self._dotLastInvoke = 0.0
		# 区域键连发抑制（1.0.4 起，改按“按键松开”判断）：
		# 1.0.2 的 0.35 秒窗口对区域键先天无效——每次区域读执行要
		# 0.5–3.5 秒，按住时两次执行开头相隔数秒，永远落不进窗口
		# （监视槽键能用同款只因其执行是瞬时的；NVDA 自身的
		# getLastScriptRepeatCount 同样按执行开始时间算、默认 500
		# 毫秒窗口，对慢速脚本一样失明——2026-12-07 核查 NVDA
		# master inputCore.py/keyboardHandler.py 确认；同日用户按住
		# 实测：主图 10 秒内连读 7 次，0.35 秒窗口确已失效）。
		# 新做法：注册 inputCore.decide_handleRawKey，在 NVDA 处理
		# 之前看到每一次原始按下/松开，按小键盘扫描码记“本次按键
		# 是何时开始的”(_rgKeyPressStart)；一次调用只当“本次按键开始
		# 于上次已接受执行的开始之后”才算新按键，否则是同一按键的
		# 按住连发或排队尾巴，直接忽略。_rgKeyLast/_rgKeyLastEnd/
		# _rgBusy 是 1.0.5 的第二道防线（执行后窗口，1.0.6 放宽
		# 到 1.0 秒），见 _readChartRegion；1.0.4 的 0.35 秒退路
		# 已由它取代。
		self._rgKeyLast = None
		self._rgKeyLastEnd = 0.0
		self._rgBusy = {}
		self._rgKeyPressStart = {}
		self._rgDownNow = set()
		self._rgLastAccept = {}
		self._rgRawOK = False
		try:
			inputCore.decide_handleRawKey.register(self._onRawKey)
			self._rgRawOK = True
			log.info("liuTools: decide_handleRawKey 已注册，区域键抑制用按键跟踪")
		except Exception:
			log.info("liuTools: decide_handleRawKey 不可用，区域键抑制改用执行后窗口")
		# 监视综述键（Shift+Win+小键盘加号）按键流状态：单击排定
		# 120 毫秒后朗读综述；按住满 600 毫秒判长按、停全部监视
		# （蜂鸣确认、松开后补播报），判定只认同一键的连发流
		self._ovPending = None
		self._ovPressStart = 0.0
		self._ovLastInvoke = 0.0
		self._ovClickDone = False
		self._ovLatched = False
		self._ovHoldLater = None
		self._stopAnnouncePending = False
		# 区域加号键（NVDA+Shift+小键盘加号）按键流状态：单击朗读
		# 区域综述、长按进入删除状态（通达信辅助 1.0 起取代
		# 原 NVDA+Shift+Q）；_rgCancelledDelete 记本轮单击是否
		# 刚取消了删除状态（防同轮长按又重新进入）
		self._rgPending = None
		self._rgPressStart = 0.0
		self._rgLastInvoke = 0.0
		self._rgClickDone = False
		self._rgCancelledDelete = False
		self._rgLatched = False
		self._rgHoldLater = None
		# 长按的语音先存着、松开后再播报：按住期间键盘连发会把
		# 语音吞掉（与监视停全部的松开后补播报同一教训，1.0.1 起）
		self._rgSpeechOnRelease = None
		# 自定义区域双套（1.6.8，用户定）：股票套/指数套各
		# 9 个槽位，Alt+小键盘加号循环切换
		self._regionSets = self._loadCustomRegions()
		# 画区域进行中：已设的起点（像素框＋窗口矩形＋摘要）
		self._markStart = None
		# 0.1.27 起选键改纯语音交互（0.1.26 的 wx 弹窗在真机上
		# 会让 NVDA 无声，故弹窗路线废弃）：画好待绑定的区域
		# （等用户按区域键选槽位）
		self._pendingRegion = None
		# 删除状态：0.1.28 起一步到位（进入后下一次区域键即删除
		# 该键的自定义区域）；通达信辅助 1.0 起进入方式改为长按
		# 区域加号键，原 NVDA+Shift+Q 取消（用户定案）
		self._deleteMode = False
		# 键盘精灵（1.4，用户 2026-12-08 定）：浏览模式开时，
		# 打字弹出键盘精灵就报“第一项，共N项”，上下光标移动
		# 选中项时跟读；默认选中第一项。插件只观察按键与抓取
		# 弹窗文字朗读，不模拟光标、不操作窗口（守 2026-11-29
		# 红线）。_wizItems 是上次抓到的列表，_wizIndex 是选中
		# 序号。1.4.5 起光标跟读改直读高亮行（选中行背景深蓝
		# RGB(32,32,128)、白字，格式字段可识别），不再靠序号
		# 推算——列表顺序会翻转，推算曾脱节（插件报太辰光、
		# 回车实际开天臣医疗，2026-12-08 真机日志）。
		self._wizItems = []
		self._wizIndex = 0
		self._wizActive = False
		self._wizLater = None
		self._wizMoveLater = None

	def terminate(self):
		for attr in (
			"_ovPending",
			"_ovHoldLater",
			"_rgPending",
			"_rgHoldLater",
			"_wizLater",
			"_wizMoveLater",
		):
			later = getattr(self, attr, None)
			if later is not None:
				try:
					later.Stop()
				except Exception:
					pass
				setattr(self, attr, None)
		self._clearWatch(announce=False)
		if self._mode:
			self._unbindModeGestures()
			self._mode = False
		if getattr(self, "_rgRawOK", False):
			try:
				inputCore.decide_handleRawKey.unregister(self._onRawKey)
			except Exception:
				pass
		super().terminate()

	# ------------------------------------------------------------------
	# 模式开关
	# ------------------------------------------------------------------
	@script(
		description="开启或关闭行列浏览模式",
		category=CATEGORY,
		gestures=["kb:NVDA+z"],
	)
	@_guard
	def script_toggleGridMode(self, gesture):
		log.info("liuTools: 收到 NVDA+Z，切换前模式=%s" % ("开" if self._mode else "关"))
		if self._mode:
			self._unbindModeGestures()
			self._mode = False
			self._clearWatch(announce=False)
			# 关模式作废未完成的画区域/选键/删除状态（原区域保留）
			self._markStart = None
			self._pendingRegion = None
			self._deleteMode = False
			self._wizClear()
			log.info("liuTools: 模式关")
			_cancelSpeechSafe()
			ui.message("行列浏览关")
			return
		self._mode = True
		self._bindModeGestures()
		self._row = 0
		self._col = 0
		self._rowKey = ""
		self._rowY = None
		self._colX = None
		_cancelSpeechSafe()
		ui.message("行列浏览开")
		grid = self._captureGridSafe()
		if grid is None:
			log.error("liuTools: 开启模式时未抓到任何屏幕文字")
			return
		self._adoptGrid(grid, self._pageKey())
		firstRow = [grid.rows[0][c].text for c in sorted(grid.rows[0])]
		log.info(
			"liuTools: 模式开，抓到 %d 行 x %d 列，名称列=%s，第一行=%s"
			% (len(grid.rows), grid.ncols, grid.nameCol, " | ".join(firstRow))
		)
		log.info("liuTools: 抓取明细 %s" % getattr(self, "_lastStats", ""))
		self._dumpGridTail(grid)
		self._col = self._firstCol(grid, 0)
		self._speakCell(grid, self._row, self._col, interrupt=False)

	@staticmethod
	def _isTongdaxinForeground():
		try:
			fg = api.getForegroundObject()
		except Exception:
			return False
		if fg is None:
			return False
		name = getattr(fg, "name", "") or ""
		className = str(getattr(fg, "windowClassName", "") or "")
		return "通达信" in name or "TdxW_MainFrame_Class" in className

	@staticmethod
	def _captureScale(ys):
		"""按本次抓取内容纵向跨度估的缩放系数（基准跨度 950）。

		不同机器/分辨率/系统缩放下，同一界面的坐标会整体放大
		或缩小；像素阈值一律乘这个系数，就不再依赖某台机器的
		绝对坐标。系数钳在 0.7–2.5，跨度不足时取 1.0。
		"""
		ys = [y for y in ys if y is not None]
		if len(ys) < 2:
			return 1.0
		span = max(ys) - min(ys)
		if span <= 0:
			return 1.0
		return min(2.5, max(0.7, span / 950.0))

	@staticmethod
	def _assignRowToCols(row, centers):
		"""把一行的格子按表头各列中心归列，返回 {列号: 格}。

		每格归到最近的表头中心；同列已有格时，无论横坐标差
		多远都并进去（文字以空格连接，横坐标取均值），不丢字。
		底部指数栏超出表头最右列，尾部块（“总成交”的金额、
		站点名）与已并格的横坐标差常超 100，旧规则（只并 ≤100
		的块）会把金额丢掉（2026-12-07 自选股实测：末格只到
		“总成交”，11574亿读不到）。同一行里两块落到同一列，
		本就是同一格的内容（或其续块），并入不会串列。
		"""
		ncols = len(centers)
		cols = {}
		for c in row:
			ci = min(range(ncols), key=lambda i: abs(centers[i] - c.x))
			if ci in cols:
				prev = cols[ci]
				prev.text = prev.text + " " + c.text
				prev.x = (prev.x + c.x) // 2
				continue
			cols[ci] = c
		return cols

	def _clusterChartCellGroups(self, grid):
		"""把一次抓取的格子按纵坐标聚成视觉行，返回每行的格子列表。

		分组规则与 _clusterChartLines 完全一致（行首格锚定＋行内
		字高中位数×0.6 容差），这里保留格子本体，供自定义区域
		按行取包围框、按横坐标过滤（0.1.26）。
		"""
		cells = [c for row in grid.rows for c in row.values() if c.text.strip()]
		cells.sort(key=lambda c: (c.y, c.x))
		fallbackTol = 10 * self._captureScale([c.y for c in cells])
		groups = []
		for cell in cells:
			if groups:
				rowCells = groups[-1][1]
				heights = sorted(
					c.height for c in rowCells + [cell] if c.height > 0
				)
				if heights:
					# 容差随行内字高走：换分辨率/缩放时字号同比变
					# 化，容差自动跟随；与行首格比，避免平均值漂
					# 移把相邻行链式并进来（0.1.24 回传版的可取处）
					tol = max(2, int(heights[len(heights) // 2] * 0.6))
				else:
					tol = fallbackTol
				if abs(cell.y - groups[-1][0]) <= tol:
					rowCells.append(cell)
					continue
			groups.append([cell.y, [cell]])
		return [rowCells for _anchorY, rowCells in groups]

	def _clusterChartLines(self, grid):
		"""把一次抓取的格子按纵坐标聚成视觉行。

		返回 [(行平均纵坐标, 无分隔拼接文本, 朗读文本, 首格横坐标), ...]，按纵
		坐标升序。拼接文本供关键词/锚点匹配：抓取常把“开”和数值
		切成两个格，带分隔符就匹配不上；朗读文本以中文逗号连各格。
		"""
		lines = []
		for rowCells in self._clusterChartCellGroups(grid):
			rowCells.sort(key=lambda c: c.x)
			y = round(sum(c.y for c in rowCells) / len(rowCells))
			concat = "".join(c.text for c in rowCells)
			speak = "，".join(c.text for c in rowCells)
			lines.append((y, concat, speak, rowCells[0].x))
		return lines

	@staticmethod
	def _lineBoxFromCells(cells, scale, anchorX=None):
		"""一行格子的包围框 (左, 上, 右, 下)，像素（自定义区域用）。

		格子坐标是中心点：上下按行内字高中位数的一半展开；左
		右取格子中心范围再各留 60×缩放系数 的边。横向还要防
		同行远处挂着的异段文字（如副图行同高度最右侧的分时轴
		数字）：自左向右第一个大于 300×缩放系数 的横向断口之
		后的内容不算本行主体，右沿在此截断。
		"""
		heights = sorted(c.height for c in cells if c.height > 0)
		halfH = (heights[len(heights) // 2] / 2.0) if heights else 6 * scale
		top = min(c.y for c in cells) - halfH
		bottom = max(c.y for c in cells) + halfH
		xs = sorted(c.x for c in cells)
		gapLimit = 300 * scale
		# 按横向断口切段，取锚点格所在段（2026-12-09）：
		# 右侧统计栏行与左侧图表文字同高成一行时，旧法左沿
		# 取整行最左，框横跨全屏，朗读把左侧副图标题（如
		# RPS 参数行）一并读进来。锚点即画区域时光标所在格。
		segments = [[xs[0]]]
		for i in range(1, len(xs)):
			if xs[i] - xs[i - 1] > gapLimit:
				segments.append([xs[i]])
			else:
				segments[-1].append(xs[i])
		seg = segments[0]
		if anchorX is not None:
			for cand in segments:
				if cand[0] - gapLimit <= anchorX <= cand[-1] + gapLimit:
					seg = cand
					break
		padX = 60 * scale
		return (seg[0] - padX, top, seg[-1] + padX, bottom)

	@staticmethod
	def _boxToProps(box, winRect):
		"""像素框 -> 相对窗口的比例框 [rx0, ry0, rx1, ry1]（钳 0..1）。"""
		left, top, right, bottom = box
		wl, wt, wr, wb = winRect
		w = max(1, wr - wl)
		h = max(1, wb - wt)

		def clamp(v):
			return min(1.0, max(0.0, v))

		return [
			round(clamp((left - wl) / w), 4),
			round(clamp((top - wt) / h), 4),
			round(clamp((right - wl) / w), 4),
			round(clamp((bottom - wt) / h), 4),
		]

	@staticmethod
	def _propsToBox(props, winRect):
		"""比例框 -> 像素框 (左, 上, 右, 下)。"""
		wl, wt, wr, wb = winRect
		w = max(1, wr - wl)
		h = max(1, wb - wt)
		return (
			wl + props[0] * w,
			wt + props[1] * h,
			wl + props[2] * w,
			wt + props[3] * h,
		)

	def _customLinesInBox(self, groups, box):
		"""从聚类行组里挑落在像素框内的行，返回 [(平均纵坐标, 朗读文本)]。

		行按其平均纵坐标落在框内判定；朗读文本只取中心横坐标
		落在框内的格子（同线框外文字不读），按横坐标排序拼接。
		"""
		left, top, right, bottom = box
		out = []
		for rowCells in groups:
			y = round(sum(c.y for c in rowCells) / len(rowCells))
			if not (top <= y <= bottom):
				continue
			inside = sorted(
				(c for c in rowCells if left <= c.x <= right),
				key=lambda c: c.x,
			)
			if not inside:
				continue
			out.append((y, "，".join(c.text for c in inside)))
		return out

	def _chartRegionLines(self, lines, region):
		"""从视觉行里挑出顶部/数据行区域的行（朗读文本列表）。

		面板类区域（主图/副图一..四）走 _chartPanes 按位置切分，
		不在此处处理。顶部只认数据行及其以上的行（结构性边界，
		不依赖标题定位成败）；数据行即同行含开高低收的那一行。
		"""
		if region == "top":
			dataIdx = None
			for i, (_y, concat, _s, _x) in enumerate(lines):
				if (
					"开" in concat
					and "高" in concat
					and "低" in concat
					and "收" in concat
				):
					dataIdx = i
					break
			if dataIdx is None:
				cutoff = self._firstTitleY(lines)
				head = [
					ln for ln in lines if cutoff is None or ln[0] < cutoff
				]
			else:
				head = lines[: dataIdx + 1]
			out = []
			for _y, concat, speak, _x in head:
				if (
					"时间" in concat
					or ("开" in concat and "收" in concat)
					or self._structuralItems(speak)
				):
					out.append(speak)
			return out
		if region == "ohlc":
			for _y, concat, speak, _x in lines:
				if (
					"开" in concat
					and "高" in concat
					and "低" in concat
					and "收" in concat
				):
					return [speak]
			return []
		return []

	def _chartAreaStart(self, lines):
		"""分析图指标区的起始行下标：数据行（开高低收行）的下一行。

		找不到数据行时，退到第一行能重组出逐项的行（跳过含“时
		间”的信息行）；都没有则返回 len(lines)（无指标区）。
		"""
		for i, (_y, concat, _s, _x) in enumerate(lines):
			if (
				"开" in concat
				and "高" in concat
				and "低" in concat
				and "收" in concat
			):
				return i + 1
		leftEdge = min((ln[3] for ln in lines), default=0)
		scale = self._captureScale([ln[0] for ln in lines])
		for i, (_y, _c, speak, x) in enumerate(lines):
			if (
				x - leftEdge <= 200 * scale
				and "时间" not in speak
				and self._structuralItems(speak)
			):
				return i
		return len(lines)

	def _structuralItems(self, speak):
		"""结构性逐项判定：比朗读重组严，供标题行/页眉行识别。

		要求：至少一项带值（排除单独的“X10”式乘数标签）；时钟
		“00:35:31”式冒号切出的纯数字标签项不算（排除菜单行）；
		整行须含冒号标签或单字裸标签（排除靠“F10”式字母数字
		标签混进来的分类行）。返回重组结果或 None。
		"""
		parsed = self._parseChartItems(speak)
		if not parsed:
			return None
		_head, items, _tail = parsed
		items = [
			(l, v)
			for l, v in items
			if not (l.isdigit() and (":" in v or "：" in v))
		]
		if not items or not any(v for _l, v in items):
			return None
		toks = [t.strip() for t in speak.split("，") if t.strip()]
		if not any(
			(":" in t or "：" in t) or t in CHART_BARE_LABELS or t == "流通"
			for t in toks
		):
			return None
		return parsed

	def _eligibleTitleIdx(self, area, scale):
		"""指标区里可作面板标题行的下标（按纵坐标升序）。

		标题行须通过结构性判定、且贴近本次抓取的左边缘（首格
		横坐标与最左相差 ≤200×缩放系数，排除右侧盘口区的行）；
		与上一标题行纵距 ≤40×缩放系数像素的视为同一行被聚类
		拆开，不另算一个面板。阈值随缩放系数走，换机器/分辨率
		/系统缩放时按比例自适应，不依赖绝对坐标。
		"""
		leftEdge = min((ln[3] for ln in area), default=0)
		out = []
		lastY = None
		for i, (y, _c, s, x) in enumerate(area):
			if x - leftEdge > 200 * scale or not self._structuralItems(s):
				continue
			if lastY is not None and y - lastY <= 40 * scale:
				continue
			out.append(i)
			lastY = y
		return out

	def _firstTitleY(self, lines):
		start = self._chartAreaStart(lines)
		area = lines[start:]
		scale = self._captureScale([ln[0] for ln in lines])
		titles = self._eligibleTitleIdx(area, scale)
		return area[titles[0]][0] if titles else None

	def _chartPanes(self, lines):
		"""把指标区视觉行按位置切成面板，返回 [主图, 副图一, ...]。

		能重组成逐项的行视为面板标题行；标题行与其后、下一标题
		行之前的行归同一面板。主图标题行之后 400×缩放系数像素内若夹有无
		标题行（副图标题没抓到时只剩刻度等内容），把这些行单独
		算作下一个面板，避免面板序号错位。面板与指标名称无关：
		谁在这个位置就读谁，朗读用图上实际标题。
		"""
		start = self._chartAreaStart(lines)
		area = lines[start:]
		scale = self._captureScale([ln[0] for ln in lines])
		# 页面底部条（指数栏/分类栏）不属于任何面板，要截掉，
		# 免得最后一个面板把底部条一并读进去（0.1.24 回传版
		# 多行朗读暴露的问题）。但截断点只能取最后一个标题行
		# 以下的底部条：真机实测（2026-11-30 长春高新/通策医疗）
		# 分类栏文字会被显示模型记到副图区中间（纵坐标约 764，
		# 夹在副图三与副图四之间），在该处截断会把其后的 RPS
		# 面板整段误杀（面板只剩 4 个、副图四读不到）。
		titleIdx = self._eligibleTitleIdx(area, scale)
		lastTitle = titleIdx[-1] if titleIdx else -1
		for ci, ln in enumerate(area):
			if ci > lastTitle and self._isBottomStrip(ln):
				area = area[:ci]
				break
		# 截断点以上残留的底部条样行（同上，混进副图区的假
		# 分类栏行）不属于任何面板，直接剔除，免得混进相邻
		# 面板的补读；标题行必过结构性判定、底部条行必不过，
		# 剔除不会误伤标题。
		area = [ln for ln in area if not self._isBottomStrip(ln)]
		# 盘口行不属于任何指标面板，直接剔除（与底部条同款）：
		# 五档盘口另有小键盘8 专读，面板只读指标。盘口顶行在
		# 左边缘（1.0.6 教训），只靠左边缘过滤拦不住，须按内
		# 容剔除；其余盘口行在右侧，标题判定与 pre 补读本就排
		# 除，这里一并清掉、免得漏网。
		area = [ln for ln in area if not self._isOrderBookLine(ln[2])]
		titleIdx = self._eligibleTitleIdx(area, scale)
		if not titleIdx:
			return []
		panes = []
		for k, ti in enumerate(titleIdx):
			end = titleIdx[k + 1] if k + 1 < len(titleIdx) else len(area)
			panes.append(area[ti:end])
		if len(panes[0]) > 1:
			titleY = panes[0][0][0]
			extra = []
			for ln in panes[0][1:]:
				if ln[0] - titleY > 400 * scale:
					break
				if self._parseChartItems(ln[2]):
					continue
				extra.append(ln)
			if extra:
				panes[0] = panes[0][:1]
				panes.insert(1, extra)
		# 数据行与第一个标题行之间的行（如主图状态行）归主图
		# 面板补读，不改变面板计数（0.1.24 回传版的问题意识）；
		# 纯刻度行（如主图右侧坐标轴数字）在切分阶段就剔除。
		# 补读只取贴近左边缘的行（与标题行判定同款，排除右侧
		# 盘口区的行）：富抓取时盘口行（卖一–卖五/买一–买五、
		# 委比、现价等）夹在数据行与第一标题行之间，若一并补
		# 进主图，主图键会读成盘口（2026-12-07 振石股份实测：
		# 主图面板首行变成“14.81，委比…”）。
		leftEdge = min((ln[3] for ln in area), default=0)
		pre = [
			ln
			for ln in area[: titleIdx[0]]
			if not self._isNumericOnlyLine(ln[2])
			and ln[3] - leftEdge <= 200 * scale
		]
		if pre:
			panes[0] = pre + panes[0]
		return panes

	@staticmethod
	def _isBottomStrip(line):
		"""页面底部条：指数栏（含“总成交”）或分类栏（以“扩展”起头）。"""
		_y, concat, speak, _x = line
		return "总成交" in concat or speak.startswith("扩展")

	@staticmethod
	def _isOrderBookLine(speak):
		"""盘口行：委比/委差与卖一–卖五/买一–买五，只属于右侧盘口区，
		绝不属于任何指标面板。注意盘口顶行（“36.52，36.52，委比，…
		”，横坐标约 56）在左边缘，1.0.6 的左边缘过滤拦不住它，
		须按内容剔除（2026-12-07 通策医疗 1.0.6 日志：主图面板首
		行仍是“36.52，36.52，委比，12.50%，委差”）。"""
		return any(
			k in speak
			for k in (
				"委比",
				"委差",
				"卖一",
				"卖二",
				"卖三",
				"卖四",
				"卖五",
				"买一",
				"买二",
				"买三",
				"买四",
				"买五",
			)
		)

	def _regionPresent(self, lines, region):
		if region in PANE_LABELS:
			return PANE_ORDER.index(region) < len(self._chartPanes(lines))
		return bool(self._chartRegionLines(lines, region))

	@staticmethod
	def _parseChartItems(speak):
		"""把一行朗读文本（格以“，”分隔）重组成 (头, [(标签, 值)], 尾)。

		抓取常把“标签：”与数值切成两格、箭头自成一格，这里逐格
		拼回逐项：以冒号结尾、单字裸标签（开高低收等）、或字母+
		数字（RPS10、D1）为标签，其后第一格为值，↑↓ 并入前项的
		值。解析不出任何项时返回 None，调用方回退原始朗读。
		"""
		toks = [t.strip() for t in speak.split("，") if t.strip()]
		if not toks:
			return None
		atoms = []
		for tok in toks:
			if tok in ("↑", "↓"):
				atoms.append(("arrow", tok))
				continue
			if len(tok) >= 2 and tok[-1] in ":：":
				atoms.append(("label", tok[:-1]))
				continue
			colon = -1
			for i, ch in enumerate(tok):
				if ch in ":：":
					colon = i
					break
			if 0 < colon < len(tok) - 1:
				atoms.append(("label", tok[:colon]))
				atoms.append(("word", tok[colon + 1:]))
				continue
			if tok == "流通":
				atoms.append(("label", tok))
				continue
			if tok.startswith("流通") and len(tok) > 2:
				rest = tok[2:]
				if rest[0].isdigit() or rest[0] in "-+":
					atoms.append(("label", "流通"))
					atoms.append(("word", rest))
					continue
			if len(tok) == 1 and tok in CHART_BARE_LABELS:
				atoms.append(("label", tok))
				continue
			if (
				tok[0] in CHART_BARE_LABELS
				and len(tok) > 1
				and (tok[1].isdigit() or tok[1] in "-+")
			):
				atoms.append(("label", tok[0]))
				atoms.append(("word", tok[1:]))
				continue
			i = 0
			while i < len(tok) and tok[i].isascii() and tok[i].isalpha():
				i += 1
			if 0 < i < len(tok) and tok[i:].isdigit():
				atoms.append(("label", tok))
				continue
			atoms.append(("word", tok))
		head = []
		items = []
		tail = []
		cur = None
		for kind, text in atoms:
			if kind == "label":
				cur = [text, ""]
				items.append(cur)
			elif kind == "arrow":
				if cur is not None and cur[1]:
					cur[1] += text
				elif items:
					items[-1][1] += text
			else:
				if cur is not None and not cur[1]:
					cur[1] = text
				elif not items:
					head.append(text)
				else:
					tail.append(text)
		if not items:
			return None
		return "".join(head), items, tail

	@staticmethod
	def _formatChartItems(parsed):
		head, items, tail = parsed
		body = "，".join(
			("%s %s" % (label, value)).strip() for label, value in items
		)
		out = (head + "：" + body) if head else body
		if tail:
			out += "，" + "，".join(tail)
		return out

	def _formatRegionSpeech(self, region, selected):
		"""顶部/数据行逐行重组为逐项文本；解析失败回退原始行。

		技术指标行全项照读（0.1.17 用户定案）：值为“-”的项不跳
		过、不压缩。数字一律照抓取原文，不改不补。
		"""
		parts = []
		for s in selected:
			parsed = self._parseChartItems(s)
			parts.append(self._formatChartItems(parsed) if parsed else s)
		return "；".join(parts)

	@staticmethod
	def _isNumericOnlyLine(speak):
		"""一行是否只有刻度类内容。

		刻度类包括单个数字、百分比，以及数字区间（如主图灰带
		标注“31.22 - 30.82”）；0.1.22 实测区间形漏过旧判定被
		读进主图朗读，0.1.23 起把区间与正负号一并认作刻度。
		"""
		toks = [t.strip() for t in speak.split("，") if t.strip()]
		if not toks:
			return False
		for t in toks:
			core = t.replace(" ", "").replace("%", "").replace("−", "-")
			parts = core.split("-")
			for i, part in enumerate(parts):
				if part in ("", "+"):
					if i == 0 and len(parts) > 1:
						continue
					return False
				if not part.replace(".", "").isdigit():
					return False
		return True

	def _paneSpeech(self, region, paneLines):
		"""读一个面板：有标题行就读图上实际标题＋逐项内容。

		标题行不一定是面板第一行（主图面板可能并有数据行下方
		的状态行）；标题之外的内容行一并补读，但纯刻度行与
		“X10”式乘数标签行不读。面板没抓到标题行（只剩刻度等
		内容）时用位置名打头：纯刻度明说只有刻度，其余照原文。
		"""

		titleI = None
		titleParsed = None
		for i, (_y, _c, s, _x) in enumerate(paneLines):
			parsed = self._structuralItems(s)
			if parsed:
				titleI, titleParsed = i, parsed
				break
		if titleParsed is not None:
			parts = [self._formatChartItems(titleParsed)]
			for i, (_y, _c, s, _x) in enumerate(paneLines):
				if i == titleI or self._isNumericOnlyLine(s) or "X10" in s:
					continue
				rowParsed = self._parseChartItems(s)
				parts.append(
					self._formatChartItems(rowParsed) if rowParsed else s
				)
			return "；".join(parts)
		label = PANE_LABELS[region]
		speaks = [s for _yy, _cc, s, _xx in paneLines]
		if all(self._isNumericOnlyLine(s) for s in speaks):
			nums = []
			for s in speaks:
				nums.extend(t.strip() for t in s.split("，") if t.strip())
			return "%s：只有刻度：%s" % (label, "，".join(nums))
		return "%s：%s" % (label, "；".join(speaks))

	def _bestChartLines(self, region=None):
		"""连抓最多 6 次（间隔 0.6 秒），取最合适的一份视觉行。

		分析图页抓取状态翻覆（贫乏约 330 字、丰富约 1300 字），单
		次抓取常只有边框文字。页面静止时文字不经重绘、显示模型无
		从记录（用户按光标键能读到，正是因为光标移动触发整页重
		绘）；插件按硬性原则只读取、不请求重绘、不模拟按键，故
		0.1.16 起把连抓窗口放宽到约 3 秒，多等页面自身的重绘时机
		（如指数栏约 20 秒一轮的版式轮换、行情跳动）。面板类区域
		要在丰富态才数得准（≥700 字）；且某面板内容整段没抓到
		时面板会少一个、后面序号顺移（0.1.22 实测副图一首按读成
		MACD），故 0.1.23 起面板键提前采用还要求连续两次抓取的
		面板数一致；抓满后取面板数最多的一份（并列取字数最多）。
		其余区域一旦定位到立即采用。
		"""
		isPane = region in PANE_LABELS
		best = None
		bestPanes = -1
		prevPaneCount = None
		for attempt in range(6):
			grid = self._captureGridSafe()
			if grid is not None:
				lines = self._clusterChartLines(grid)
				total = sum(len(c) for _y, c, _s, _x in lines)
				if not isPane:
					if best is None or total > best[0]:
						best = (total, lines)
					if region is not None:
						if self._chartRegionLines(lines, region):
							return lines
						if total >= 800:
							return lines
				else:
					paneCount = len(self._chartPanes(lines))
					if best is None or (paneCount, total) > (
						bestPanes,
						best[0],
					):
						best = (total, lines)
						bestPanes = paneCount
					if (
						total >= 700
						and prevPaneCount is not None
						and paneCount == prevPaneCount
						and self._regionPresent(lines, region)
					):
						return lines
					prevPaneCount = paneCount
			if attempt < 5:
				time.sleep(0.6)
		return best[1] if best is not None else None

	def _onRawKey(self, vkCode, scanCode, extended, pressed, injected):
		# 原始按键回调（inputCore.decide_handleRawKey，钩子线程）：
		# 只跟踪九个小键盘数字键，按扫描码记“本次按键是何时开始
		# 的”。按下时若键此前是松开的，就是本次按键的开始（不是
		# 连发）；按住期间的自动重复按下不再更新开始时刻；松开时
		# 只清按下标记。只做字典/集合操作，不记日志、不发语音、
		# 不碰 UI；恒返回 True，绝不拦截任何按键。
		slot = SCANCODE_TO_SLOT.get(scanCode)
		if slot is not None:
			now = time.time()
			# 诊断（1.0.7）：只记原始事件（扫描码/按下或松开/时刻），
			# 供主线程在疑似连发被接受时写进日志，看钩子到底收到了
			# 什么（按住期间有没有松开事件、扫描码是否漂移）。只做
			# 列表操作、不记日志、不碰 UI，留最近 20 条。
			ev = getattr(self, "_rgRawEvents", None)
			if ev is None:
				ev = self._rgRawEvents = []
			ev.append((scanCode, pressed, now))
			del ev[:-20]
			if pressed:
				if scanCode not in self._rgDownNow:
					self._rgKeyPressStart[slot] = now
					self._rgDownNow.add(scanCode)
				elif now - self._rgKeyPressStart.get(slot, now) > 60.0:
					# 保险：一次按键不可能按住 60 秒以上；若跟踪状态卡住
					# （漏了松开事件），把这次按下当作新按键的开始，防
					# 区域键永久失灵。代价是超长按住 60 秒后多读一次。
					self._rgKeyPressStart[slot] = now
			else:
				self._rgDownNow.discard(scanCode)
		# 键盘精灵（1.4）：浏览模式开时观察打字与上下光标，
		# 投递到主线程处理；钩子线程只做集合判断与投递。
		# 上下光标须带 extended 标记（主键盘光标键），免得把
		# 小键盘 8/2（NumLock 关时 vkCode 同为 0x26/0x28）误认。
		if pressed and not injected and getattr(self, "_mode", False):
			if vkCode in WIZ_KEYS and (vkCode not in WIZ_NAV_VKS or extended):
				try:
					queueHandler.queueFunction(
						queueHandler.eventQueue, self._wizOnKey, vkCode
					)
				except Exception:
					pass
		return True

	# ------------------------------------------------------------------
	# 键盘精灵（1.4）：浏览模式开时，打字弹出键盘精灵就报
	# “第一项，共N项”，上下光标移动选中项时跟读。只观察按键
	# 与抓取弹窗文字朗读，不模拟光标、不操作窗口。
	# ------------------------------------------------------------------
	def _wizOnKey(self, vkCode):
		"""主线程：处理观察到的打字/光标/关闭键。"""
		try:
			log.debug(
				"liuTools: 键盘精灵按键 vk=0x%02X 模式=%s" % (vkCode, self._mode)
			)
			if not self._mode:
				return
			if vkCode in WIZ_CLOSE_VKS:
				if self._wizActive:
					log.debug(
						"liuTools: 键盘精灵关闭键（%s），清除状态"
						% ("回车" if vkCode == 0x0D else "Esc")
					)
					if vkCode == 0x0D:
						# 诊断：回车后前台变成什么（分析图还是
						# 仍在列表），客观记录开图与否
						wx.CallLater(600, self._wizLogForegroundAfterEnter)
				self._wizClear()
				return
			if vkCode in WIZ_NAV_VKS:
				log.debug(
					"liuTools: 键盘精灵光标键 %s，active=%s 项数=%d"
					% (
						"下" if vkCode == 0x28 else "上",
						self._wizActive,
						len(self._wizItems),
					)
				)
				if self._wizActive and self._wizItems:
					self._wizMove(1 if vkCode == 0x28 else -1)
				return
			log.debug(
				"liuTools: 键盘精灵输入键 vk=0x%02X 模式=%s" % (vkCode, self._mode)
			)
			# 输入键：防抖后检查弹窗（连打只查最后一次）
			if self._wizLater is not None:
				try:
					self._wizLater.Stop()
				except Exception:
					pass
				self._wizLater = None
			self._wizLater = wx.CallLater(WIZ_DEBOUNCE_MS, self._wizCheck)
		except Exception:
			log.error("liuTools: 键盘精灵按键处理出错", exc_info=True)

	def _wizCheck(self):
		"""防抖到期：抓键盘精灵列表并播报第一项与总项数。"""
		self._wizLater = None
		try:
			# 注意（2026-12-08 真机日志）：键盘精灵弹出后前台
			# 窗口就是弹窗本身（name='Tdx' class=#32770 对话框，
			# 焦点在 Edit 输入框），不再是通达信主框架，所以这里
			# 不能用 _isTongdaxinForeground() 把关，否则检查被
			# 静默拦下、永不朗读。是否真是键盘精灵由抓取判定。
			if not self._mode:
				return
			start = time.time()
			items, source, selIndex = self._captureWizardItems()
			elapsed = int((time.time() - start) * 1000)
			if not items:
				log.debug(
					"liuTools: 键盘精灵未抓到列表（耗时 %dms，来源 %s）"
					% (elapsed, source)
				)
				if self._wizActive:
					log.debug(
						"liuTools: 键盘精灵未抓到（耗时 %dms），视为已关闭" % elapsed
					)
				self._wizClear()
				return
			self._wizItems = items
			self._wizIndex = selIndex
			self._wizActive = True
			log.debug(
				"liuTools: 键盘精灵 %d 项（来源 %s，耗时 %dms），选中第 %d 项 %s"
				% (len(items), source, elapsed, selIndex + 1, items[selIndex])
			)
			_cancelSpeechSafe()
			ui.message(
				"%s，第%d项，共%d项%s"
				% (
					items[selIndex],
					selIndex + 1,
					len(items),
					"以上" if len(items) >= 16 else "",
				)
			)
		except Exception:
			log.error("liuTools: 键盘精灵检查出错", exc_info=True)

	def _wizMove(self, delta):
		"""上下光标跟读：延时重抓弹窗，直读高亮选中行播报。

		1.4.5 改直读（此前靠缓存列表+序号推算）：列表顺序会
		翻转，推算曾与通达信真实选中脱节。延时 90 毫秒等
		通达信移好高亮、也避开 NVDA 自身朗读；连按只抓播
		最后停下的那一项。重抓失败时退回序号推算。
		"""
		try:
			if not self._wizItems:
				return
			if self._wizMoveLater is not None:
				try:
					self._wizMoveLater.Stop()
				except Exception:
					pass
				self._wizMoveLater = None
			self._wizMoveLater = wx.CallLater(90, self._wizMoveCapture, delta)
		except Exception:
			log.error("liuTools: 键盘精灵跟读出错", exc_info=True)

	def _wizMoveCapture(self, delta):
		self._wizMoveLater = None
		try:
			if not self._mode or not self._wizActive:
				log.debug("liuTools: 键盘精灵跟读跳过（模式或弹窗状态已变）")
				return
			try:
				items, _source, selIndex = self._captureWizardItems()
			except Exception:
				log.error("liuTools: 键盘精灵跟读重抓异常", exc_info=True)
				items, selIndex = None, 0
			if items:
				self._wizItems = items
				self._wizIndex = selIndex
			else:
				# 重抓失败：退回缓存列表序号推算
				n = len(self._wizItems)
				if not n:
					return
				idx = self._wizIndex + delta
				self._wizIndex = max(0, min(idx, n - 1))
				items = self._wizItems
				selIndex = self._wizIndex
				log.debug("liuTools: 键盘精灵跟读重抓失败，退回序号推算")
			log.debug(
				"liuTools: 键盘精灵选中第 %d/%d 项 %s"
				% (selIndex + 1, len(items), items[selIndex])
			)
			_cancelSpeechSafe()
			ui.message(
				"%s，第%d项，共%d项%s"
				% (
					items[selIndex],
					selIndex + 1,
					len(items),
					"以上" if len(items) >= 16 else "",
				)
			)
		except Exception:
			log.error("liuTools: 键盘精灵跟读抓取出错", exc_info=True)

	def _wizLogForegroundAfterEnter(self):
		try:
			fg = api.getForegroundObject()
			log.debug(
				"liuTools: 键盘精灵回车后前台 name=%r class=%s"
				% (
					getattr(fg, "name", None),
					getattr(fg, "windowClassName", None),
				)
			)
		except Exception:
			log.error("liuTools: 回车后前台记录出错", exc_info=True)

	def _wizClear(self):
		for attr in ("_wizLater", "_wizMoveLater"):
			later = getattr(self, attr, None)
			if later is not None:
				try:
					later.Stop()
				except Exception:
					pass
				setattr(self, attr, None)
		self._wizActive = False
		self._wizItems = []
		self._wizIndex = 0

	def _captureWizardItems(self):
		"""找键盘精灵弹窗文字并解析列表。返回 (items, 来源) 或 (None, "")。

		真机实测（2026-12-08）：弹窗弹出后前台就是弹窗本身
		（name='Tdx' class=#32770 对话框，焦点 Edit 输入框），
		其显示模型文字即列表（15 项时 163 字 17 行）。故先认
		弹窗对话框直抓，解析后用列表特征校验（防把别的通达信
		对话框误认）；再以含“键盘精灵”的候选搜索兜底。诊断
		日志记前台、候选与原文，抓不到时凭日志定位。
		"""
		fg = None
		try:
			fg = api.getForegroundObject()
		except Exception:
			pass
		fgName = (getattr(fg, "name", "") or "") if fg is not None else ""
		fgClass = (
			str(getattr(fg, "windowClassName", "") or "") if fg is not None else ""
		)
		log.debug(
			"liuTools: 键盘精灵检查，前台 name=%r class=%s" % (fgName, fgClass)
		)
		if fg is not None and fgName == "Tdx" and fgClass == "#32770":
			try:
				ti = displayModel.DisplayModelTextInfo(
					fg, textInfos.POSITION_ALL
				)
				text = ti.text
			except Exception:
				log.error("liuTools: 键盘精灵弹窗直抓出错", exc_info=True)
				ti = None
				text = ""
			if ti is not None and text:
				log.debug(
					"liuTools: 键盘精灵原文（来源 弹窗直抓，%d字）%r"
					% (len(text), text[:600])
				)
				items, selIndex = self._wizardItemsFromTextInfo(ti, text)
				if items and self._looksLikeWizardItems(items):
					return items, "弹窗直抓", selIndex
				log.debug(
					"liuTools: 弹窗直抓解析 %d 项但特征校验不过，不播报"
					% len(items)
				)
		# 标题查找（便宜）先行：分析图界面弹窗弹出后前台
		# 可能仍是主框架、直抓认不到，此时靠标题找弹窗；
		# 找不到弹窗就直接返回，不做候选枚举——行列浏览
		# 按小键盘数字也会触发检查，枚举全窗口曾在分析图
		# 界面卡住 NVDA 约 2.7 秒（2026-12-08 真机日志）。
		wizHwnd = None
		try:
			_user32.FindWindowW.restype = wintypes.HWND
			hwnd = _user32.FindWindowW(None, "通达信键盘精灵")
			if hwnd and _user32.IsWindowVisible(hwnd):
				wizHwnd = hwnd
		except Exception:
			pass
		if wizHwnd is not None:
			try:
				from NVDAObjects.window import Window

				ti = Window(windowHandle=wizHwnd).makeTextInfo(
					textInfos.POSITION_ALL
				)
				text = ti.text
				if text:
					log.debug(
						"liuTools: 键盘精灵原文（来源 标题查找，%d字）%r"
						% (len(text), text[:600])
					)
					items, selIndex = self._wizardItemsFromTextInfo(ti, text)
					if items and self._looksLikeWizardItems(items):
						return items, "标题查找", selIndex
					log.debug(
						"liuTools: 标题查找解析 %d 项但特征校验不过"
						% len(items)
					)
			except Exception:
				log.error("liuTools: 键盘精灵标题查找抓取出错", exc_info=True)
		else:
			log.debug("liuTools: 键盘精灵窗口不存在，跳过候选枚举")
			return None, "", 0
		found = []  # (文字长度, 来源, textInfo, 文字)
		checked = []

		def consider(label, ti):
			try:
				text = ti.text
			except Exception:
				checked.append("%s:取文字异常" % label)
				return
			n = len(text) if text else 0
			checked.append("%s:%d字" % (label, n))
			if text and "键盘精灵" in text:
				found.append((n, label, ti, text))

		try:
			for label, ti in self._textInfoCandidates():
				consider(label, ti)
		except Exception:
			log.error("liuTools: 键盘精灵候选枚举出错", exc_info=True)
		try:
			fg = api.getForegroundObject()
			if fg is not None:
				for label, obj in self._childWindowCandidates(fg):
					try:
						consider(
							label,
							obj.makeTextInfo(textInfos.POSITION_ALL),
						)
					except Exception:
						checked.append("%s:取文字异常" % label)
		except Exception:
			log.error("liuTools: 键盘精灵子窗口枚举出错", exc_info=True)
		try:
			_user32.FindWindowW.restype = wintypes.HWND
			hwnd = _user32.FindWindowW(None, "通达信键盘精灵")
			if hwnd and _user32.IsWindowVisible(hwnd):
				from NVDAObjects.window import Window

				consider(
					"标题查找",
					Window(windowHandle=hwnd).makeTextInfo(
						textInfos.POSITION_ALL
					),
				)
			else:
				checked.append("标题查找:无")
		except Exception:
			checked.append("标题查找:异常")
		if not found:
			log.debug(
				"liuTools: 键盘精灵未找到。候选 %s" % "；".join(checked)
			)
			return None, "", 0
		found.sort(key=lambda t: t[0])
		_n, source, ti, text = found[0]
		log.debug(
			"liuTools: 键盘精灵原文（来源 %s，%d字）%r"
			% (source, len(text), text[:600])
		)
		items, selIndex = self._wizardItemsFromTextInfo(ti, text)
		if not items or not self._looksLikeWizardItems(items):
			log.debug(
				"liuTools: 键盘精灵原文解析 %d 项，特征校验不过，不播报"
				% len(items)
			)
			return None, "", 0
		return items, source, selIndex

	@staticmethod
	def _looksLikeWizardItems(items):
		"""列表特征校验：至少一项带市场/类型标记或括号内六位代码。

		防把别的通达信对话框（同为 #32770）文字误认成键盘精灵
		列表播报。股票项带深圳A股/上海A股/创业板/科创板等，
		指数带深圳指数等，功能键/指标/板块各有标记。
		"""
		markers = (
			"A股",
			"B股",
			"创业板",
			"科创板",
			"北交所",
			"指数",
			"功能键",
			"指标",
			"板块",
			"基金",
			"债券",
			"期货",
			"期权",
			"发现",
			"REITs",
			"其它",
			"主题",
			"专家系统",
			"主图类型",
			"在资讯中搜索",
			"问小达中问一下",
		)
		for item in items:
			if any(m in item for m in markers):
				return True
			i = item.find("(")
			if i >= 0 and item[i + 1 : i + 7].isdigit() and len(item[i + 1 : i + 7]) == 6:
				return True
		return False

	def _wizardItemsFromTextInfo(self, ti, text):
		"""弹窗 textInfo -> (列表项, 选中序号)。

		真机实测（2026-12-08）：显示模型原文里输入回显与各
		列表项首尾相连、无换行分隔。格式字段带 hwnd、baseline
		与背景色：同一 baseline 的文字段是一行，选中行背景深蓝
		RGB(32,32,128)、白字，未选行白底。按字段分行并直读
		高亮行即真实选中项（列表顺序会翻转，序号推算会脱节）。
		字段解析无结果时退回显示块纵坐标分行，选中按第一项。
		"""
		lines, selLine = self._wizardLinesFromFields(ti)
		if not lines:
			savedStats = getattr(self, "_lastStats", "")
			savedRatio = getattr(self, "_lastChunkRatio", 1.0)
			try:
				rawRows = self._extractRawRows(ti, text)
			except Exception:
				log.error("liuTools: 键盘精灵分行出错", exc_info=True)
				rawRows = None
			finally:
				self._lastStats = savedStats
				self._lastChunkRatio = savedRatio
			if not rawRows:
				log.debug("liuTools: 键盘精灵分行无结果")
				return [], 0
			rows = [sorted(r, key=lambda c: c.x) for r in rawRows if r]
			rows.sort(key=lambda r: sum(c.y for c in r) / len(r))
			lines = []
			for r in rows:
				s = " ".join(c.text.strip() for c in r if c.text.strip())
				s = " ".join(s.split())
				if s:
					lines.append(s)
			selLine = None
		log.debug(
			"liuTools: 键盘精灵分行 %d 行 %r 高亮行 %r"
			% (len(lines), lines[:20], selLine)
		)
		items = self._filterWizardLines(lines)
		selIndex = 0
		if selLine and selLine in items:
			selIndex = items.index(selLine)
		return items, selIndex

	@staticmethod
	def _wizardLinesFromFields(ti):
		"""格式字段 -> (行文字列表, 高亮行文字或 None)。

		文字段按 (hwnd, baseline) 分组，一组一行；组内任一段
		背景非白色即选中高亮行。输入回显在独立 hwnd、黑字
		白底，不会误认。解析异常返回 ([], None) 走兜底。
		"""
		try:
			rows = []  # [key, [文字段], 是否高亮]
			field = None
			for seg in ti.getTextWithFields():
				if not isinstance(seg, str):
					field = getattr(seg, "field", None) or {}
					continue
				text = seg.strip()
				if not text or field is None:
					continue
				key = (field.get("hwnd"), field.get("baseline"))
				bg = field.get("background-color")
				highlight = bg is not None and (
					getattr(bg, "red", 255),
					getattr(bg, "green", 255),
					getattr(bg, "blue", 255),
				) != (255, 255, 255)
				if rows and rows[-1][0] == key:
					rows[-1][1].append(text)
					rows[-1][2] = rows[-1][2] or highlight
				else:
					rows.append([key, [text], highlight])
		except Exception:
			log.debug("liuTools: 键盘精灵格式字段解析失败，退回坐标分行")
			return [], None
		# 残留行过滤（2026-12-08 BHZY 实测）：列表变短后，
		# 显示模型里留着上一轮列表的旧行文字（如 BHZY 只剩
		# 博汇纸业一项，文字里却还有渤海轮渡，屏幕上并不
		# 显示），计数因此多一项。真实列表行 baseline 等距
		# 连续（约 19px），残留行在旧位置、与上一行间隔
		# 明显更大；同 hwnd 内按 baseline 排序，间隔超过
		# 中位行距 1.8 倍处截断，后面的行丢弃。
		byHwnd = {}
		for row in rows:
			byHwnd.setdefault(row[0][0], []).append(row)
		# 行距基准：多行列表时用本次中位行距并缓存；只剩
		# 一两行时中位数不可信（BHZY 只剩两行、间隔本身就
		# 是残留间隔），改用缓存行距（初值 19，真机实测）。
		rowStep = getattr(GlobalPlugin, "_wizRowStep", 19)
		kept = []
		for hwndRows in byHwnd.values():
			hwndRows.sort(key=lambda r: r[0][1] or 0)
			steps = [
				hwndRows[i + 1][0][1] - hwndRows[i][0][1]
				for i in range(len(hwndRows) - 1)
				if hwndRows[i + 1][0][1] and hwndRows[i][0][1]
			]
			steps = sorted(st for st in steps if st > 0)
			if len(steps) >= 3:
				rowStep = steps[len(steps) // 2]
				GlobalPlugin._wizRowStep = rowStep
			cut = len(hwndRows)
			for i in range(len(hwndRows) - 1):
				gap = (hwndRows[i + 1][0][1] or 0) - (hwndRows[i][0][1] or 0)
				if gap > rowStep * 1.8:
					cut = i + 1
					break
			kept.extend(hwndRows[:cut])
		kept.sort(key=lambda r: r[0][1] or 0)
		lines = []
		selLine = None
		for _key, parts, highlight in kept:
			s = " ".join(" ".join(parts).split())
			if not s:
				continue
			lines.append(s)
			if highlight and selLine is None:
				selLine = s
		return lines, selLine

	@staticmethod
	def _filterWizardLines(lines):
		"""分行结果 -> 列表项：去标题行、行头输入回显、相邻重复行。

		行头可能是标题（如 Tdx）与输入回显（如 CCG、60）：
		短、无汉字、纯字母数字，连去至多三行，后面须留有
		真正的列表项。
		"""
		items = [s for s in lines if "键盘精灵" not in s]
		dropped = 0
		while len(items) > 1 and dropped < 3:
			first = items[0]
			hasCjk = any("\u4e00" <= ch <= "\u9fff" for ch in first)
			if len(first) <= 10 and not hasCjk and first.isalnum():
				items = items[1:]
				dropped += 1
			else:
				break
		# 原文末尾常重复一项（真机实测），且列表顺序会翻转使
		# 重复项与原项不相邻（如中创、长春、中创），故全文
		# 去重、保留首次出现。重复行与原行可能不完全相同
		# （如一项带拼音前缀、一项不带：BHZY 只有博汇纸业
		# 一项却报共2项，2026-12-08），故去重键去掉行首
		# 拼音/代码前缀再比；同名同代码同市场不会是两项。
		deduped = []
		seen = set()
		for s in items:
			key = s
			head, sep, rest = s.partition(" ")
			if (
				sep
				and head.isalnum()
				and any("\u4e00" <= ch <= "\u9fff" for ch in rest)
			):
				key = rest
			if key not in seen:
				seen.add(key)
				deduped.append(s)
		return deduped

	def _readChartRegion(self, region, label):
		# 连发抑制（1.0.7）：两道防线，任一判重复即忽略。
		# A（按键跟踪，1.0.4）：本次按键开始于上次已接受执行的开始
		# 之后才是新按键；否则是同一按键的按住连发或排队尾巴。
		# B（执行后窗口，1.0.5，1.0.6 放宽到 1.0 秒，1.0.7 放宽
		# 到 2.0 秒）：执行中或执行完 2.0 秒内同一键再触发也忽略，
		# 且每次忽略都把窗口后延——按住期间窗口永不过期，松开
		# 2.0 秒后新按即恢复。B 不依赖原始按键回调，是 A 在真机
		# 上失效时的兜底（2026-12-07：1.0.4 按住实测仍连读 12 次，
		# 1.0.5 仍连读，原始回调疑似未收到键；另每次重复执行都
		# 会打断正在朗读的语音、从头重读，所以按住时只听到开头）。
		# 1.0.7 另加诊断：钩子只记原始事件、主线程在疑似连发被
		# 接受时写进日志，下一份日志可看清漏网原因。
		now = time.time()
		# --- A：按键跟踪 ---
		if self._rgRawOK:
			slot = REGION_TO_SLOT.get(region)
			if slot is not None:
				pressStart = self._rgKeyPressStart.get(slot)
				lastAccept = self._rgLastAccept.get(region)
				if pressStart is None and not getattr(
					self, "_rgNoStartLogged", False
				):
					# 诊断（1.0.6，主线程日志，钩子线程不记日志）：
					# 回调已注册、按键已到脚本层，却没有任何按键开
					# 始记录，说明原始回调没收到该键（未触发或扫描
					# 码对不上），A 形同虚设、只能靠 B。只记一次。
					self._rgNoStartLogged = True
					log.info(
						"liuTools: 区域键无按键开始记录"
						"（原始回调未收到小键盘键），改用执行后窗口"
					)
				if (
					pressStart is not None
					and lastAccept is not None
					and pressStart <= lastAccept
				):
					return
				self._rgLastAccept[region] = now
		# --- B：执行后窗口（兜底） ---
		# 1.0.7：窗口由 1.0 秒放宽到 2.0 秒——1.0.6 按住实测仍连
		# 读（开高低收 1.5 秒一读），重复触发的有效间隔约 1.0–
		# 1.5 秒（键盘最慢重复约 0.5 秒＋队列/执行延迟），已贴
		# 近 1.0 秒窗口的边界；2.0 秒盖过它。代价：读完 2.0 秒
		# 内同键重按会被吞一次（用户点按间隔以秒计，极少碰到）。
		prevLast = self._rgKeyLast
		prevEnd = self._rgKeyLastEnd
		if region == prevLast and (
			self._rgBusy.get(region, False)
			or now - prevEnd <= 2.0
		):
			self._rgKeyLastEnd = now
			return
		if prevLast == region and now - prevEnd < 3.0:
			# 诊断（1.0.7，主线程日志）：同键在上次执行结束 3 秒
			# 内又被接受执行，疑似按住连发漏网。把 A 的判定依据
			# （本次按键开始、距上次接受多久）与钩子最近收到的
			# 原始事件一并记下，下一份日志可看清漏网原因。
			slot = REGION_TO_SLOT.get(region)
			ps = self._rgKeyPressStart.get(slot) if slot else None
			la = self._rgLastAccept.get(region)
			ev = list(getattr(self, "_rgRawEvents", []) or [])[-8:]
			raw = " ".join(
				"%s:%s@-%.2f" % (hex(sc), "下" if pr else "松", now - t)
				for sc, pr, t in ev
			)
			log.info(
				"liuTools: 区域键疑似连发被接受 %s 间隔 %.2f 秒"
				" 按键开始 -%.2f 秒 上次接受 -%.2f 秒 原始事件[%s]"
				% (
					region,
					now - prevEnd,
					(now - ps) if ps is not None else -1.0,
					(now - la) if la is not None else -1.0,
					raw,
				)
			)
		self._rgKeyLast = region
		self._rgKeyLastEnd = now
		self._rgBusy[region] = True
		try:
			self._readChartRegionInner(region, label)
		finally:
			self._rgBusy[region] = False
			self._rgKeyLastEnd = time.time()

	def _readChartRegionInner(self, region, label):
		self._actionBeep()
		try:
			slot = REGION_TO_SLOT.get(region)
			# 选键进行中（刚画好区域）：这次按键就是选槽位
			if self._pendingRegion is not None and slot is not None:
				pending = self._pendingRegion
				self._pendingRegion = None
				had = slot in self._customRegions
				self._saveRegionToSlot(
					slot, pending["props"], pending["summary"]
				)
				if had:
					ui.message("已覆盖小键盘%s原来的自定义区域" % slot)
				return
			# 删除状态中（刚长按加号键进入）：这次按键即删除该键
			# 删与不删都一次性退出删除状态，防误触（0.1.28 用户定案）
			if self._deleteMode and slot is not None:
				self._deleteMode = False
				if slot in self._customRegions:
					del self._customRegions[slot]
					self._saveCustomRegions()
					log.info("liuTools: 自定义区域已删除小键盘%s" % slot)
					ui.message("已删除小键盘%s的自定义区域，恢复默认" % slot)
				else:
					ui.message("小键盘%s没有自定义区域" % slot)
				return
			if not self._isTongdaxinForeground():
				ui.message("请先切换到通达信分析图")
				return
			# 该键绑了自定义区域就直读框内文字（0.1.26）；没绑
			# 的键照旧走下面的默认切分，默认方案不变。
			slot = REGION_TO_SLOT.get(region)
			if slot is not None and slot in self._customRegions:
				self._readCustomRegion(slot, label)
				return
			# 1.1 新增两个键的默认行为：小键盘8 直读五档盘口
			# 数量；小键盘9 无默认区域，未绑定只播报提示
			if region == "quote5":
				# 指数套小键盘8默认读涨跌分布（区域9的框）
				if getattr(self, "_regionSet", "stock") == "index":
					if "9" in self._customRegions:
						self._readCustomRegion("9", "涨跌分布")
					else:
						ui.message("指数区域9未绑定涨跌分布")
					return
				self._readQuote5()
				return
			if region == "slot9":
				ui.message("区域9未绑定")
				return
			lines = self._bestChartLines(region)
			if not lines:
				ui.message("没有读到分析图文字")
				return
			log.debug(
				"liuTools: 分析图视觉行 %d 条：%s"
				% (
					len(lines),
					" | ".join(
						"%d,%d:%s" % (y, x, s)
						for y, _c, s, x in lines
					),
				)
			)
			if region in PANE_LABELS:
				panes = self._chartPanes(lines)
				idx = PANE_ORDER.index(region)
				if idx >= len(panes):
					ui.message("没读到%s" % label)
					return
				log.debug(
					"liuTools: 分析图面板[%s] 共识别 %d 个面板：%s"
					% (
						label,
						len(panes),
						" | ".join(pn[0][2][:24] for pn in panes),
					)
				)
				_cancelSpeechSafe()
				ui.message(self._paneSpeech(region, panes[idx]))
				return
			selected = self._chartRegionLines(lines, region)
			if not selected:
				ui.message("没读到%s" % label)
				return
			log.debug(
				"liuTools: 分析图区域[%s] 读到 %d 行：%s"
				% (label, len(selected), " | ".join(s[:24] for s in selected))
			)
			_cancelSpeechSafe()
			ui.message(self._formatRegionSpeech(region, selected))
		except Exception:
			log.error("liuTools: 分析图区域朗读出错[%s]" % label, exc_info=True)
			ui.message("读取分析图出错")

	# ------------------------------------------------------------------
	# 自定义区域（0.1.26，用户定案）：行列模式里设起点/终点画区域，
	# 绑到 NVDA+Shift+小键盘1..9 中一键；读取时只读框内文字。
	# 区域存相对通达信主窗口的比例坐标，换分辨率/窗口大小自动
	# 跟随；存储放 NVDA 配置目录，升级插件不丢。删除：长按
	# NVDA+Shift+小键盘加号进入删除状态后按区域键即删（0.1.28
	# 一步到位；通达信辅助 1.0 起入口由 NVDA+Shift+Q 改长按加号）；
	# 修改＝重新画一遍绑到同一个键（覆盖）。
	# ------------------------------------------------------------------
	@staticmethod
	def _regionsFilePath():
		try:
			base = globalVars.appArgs.configPath
		except Exception:
			return None
		if not base:
			return None
		return os.path.join(base, REGIONS_FILENAME)

	@property
	def _customRegions(self):
		"""当前套（股票/指数）的自定义区域槽位表。"""
		return self._regionSets[getattr(self, "_regionSet", "stock")]

	@script(
		description="循环切换股票区域与指数区域",
		category=CATEGORY,
		gestures=["kb:alt+numpadPlus"],
	)
	def script_toggleRegionSet(self, gesture):
		self._actionBeep()
		self._regionSet = (
			"index" if getattr(self, "_regionSet", "stock") == "stock" else "stock"
		)
		try:
			config.conf["liuTools"]["regionSet"] = self._regionSet
		except Exception:
			pass
		log.info(
			"liuTools: 区域套切换为 %s，本套槽位=%s"
			% (self._regionSet, sorted(self._customRegions))
		)
		ui.message("指数区域" if self._regionSet == "index" else "股票区域")

	def _loadCustomRegions(self):
		sets = {"stock": {}, "index": {}}
		path = self._regionsFilePath()
		if not path or not os.path.isfile(path):
			return sets
		try:
			with open(path, "r", encoding="utf-8") as f:
				data = json.load(f)

			def parse(slots):
				out = {}
				for slot, entry in (slots or {}).items():
					if slot not in SLOT_LABELS or not isinstance(entry, dict):
						continue
					box = entry.get("box")
					if (
						isinstance(box, list)
						and len(box) == 4
						and all(isinstance(v, (int, float)) for v in box)
					):
						out[slot] = {
							"box": [float(v) for v in box],
							"summary": str(entry.get("summary", "")),
						}
				return out

			if isinstance(data.get("sets"), dict):
				sets["stock"] = parse(data["sets"].get("stock"))
				sets["index"] = parse(data["sets"].get("index"))
			else:
				# 旧版单套迁移：全归股票套；区域9 是用户在指数页
				# 画的涨跌分布，复制一份到指数套
				sets["stock"] = parse(data.get("slots"))
				if "9" in sets["stock"]:
					sets["index"]["9"] = dict(sets["stock"]["9"])
			return sets
		except Exception:
			log.error("liuTools: 读取自定义区域文件失败", exc_info=True)
			return sets

	def _saveCustomRegions(self):
		path = self._regionsFilePath()
		if not path:
			return False
		try:
			data = {"version": 2, "sets": self._regionSets}
			with open(path, "w", encoding="utf-8") as f:
				json.dump(data, f, ensure_ascii=False)
			return True
		except Exception:
			log.error("liuTools: 保存自定义区域文件失败", exc_info=True)
			return False

	def _saveRegionToSlot(self, slot, props, summary):
		self._customRegions[slot] = {"box": props, "summary": summary}
		self._saveCustomRegions()
		log.info("liuTools: 自定义区域已保存到小键盘%s %r" % (slot, summary))
		_cancelSpeechSafe()
		ui.message("已保存自定义区域到小键盘%s：%s" % (slot, summary))

	@staticmethod
	def _foregroundWindowRect():
		"""前台窗口的屏幕矩形 (左, 上, 右, 下)，取不到返回 None。"""
		try:
			fg = api.getForegroundObject()
			hwnd = fg.windowHandle if fg is not None else None
		except Exception:
			hwnd = None
		if not hwnd:
			return None
		rect = wintypes.RECT()
		try:
			if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
				return None
		except Exception:
			return None
		if rect.right - rect.left < 50 or rect.bottom - rect.top < 50:
			return None
		return (rect.left, rect.top, rect.right, rect.bottom)

	def _quote5Quantities(self, grid):
		"""从一次抓取里提取五档盘口十档的价格与挂单数量。

		返回 {档位名: (价格文本, 数量文本)}（取到的档位才
		有）。只认窗口右侧 72% 以右的盘口行：行内有独立的
		档位标签格，标签右侧依次是价格（带小数点的数）与
		数量（纯整数）；数量后面的 +/- 增减格不是纯整数、
		自然被跳过。
		"""
		cells = [
			c for row in grid.rows for c in row.values() if c.text.strip()
		]
		if not cells:
			return {}
		rect = self._foregroundWindowRect()
		if rect is not None:
			leftEdge, rightEdge = rect[0], rect[2]
		else:
			leftEdge, rightEdge = 0, max(c.x for c in cells)
		minX = leftEdge + (rightEdge - leftEdge) * 0.72
		found = {}
		# 合并格形态（1.6.5 真机实锤）：丰富态工作网格里一档
		# 常合并成一格“卖五 43.78 169”，卖五前还可能带现价
		# “30.85 卖五 30.89 38”；先按正则整格提取
		for c in cells:
			if c.x < minX:
				continue
			m = re.search(
				r"(卖[一二三四五]|买[一二三四五])\s+(\d+\.\d+)\s+(\d+)",
				c.text,
			)
			if m:
				found[m.group(1)] = (m.group(2), m.group(3))
		for rowCells in self._clusterChartCellGroups(grid):
			rowCells = sorted(rowCells, key=lambda c: c.x)
			for i, c in enumerate(rowCells):
				if c.text.strip() not in QUOTE5_LEVELS or c.x < minX:
					continue
				price = None
				for cc in rowCells[i + 1:]:
					t = cc.text.replace(",", "").strip()
					if price is None:
						if "." in t and _looksNumeric(t):
							price = t
						continue
					if t.isdigit():
						found[c.text.strip()] = (price, t)
						break
		return found

	def _readQuote5(self):
		"""五档盘口直读（1.1 新增，小键盘8 的默认行为）。

		连抓最多 6 次（间隔 0.6 秒），取到十档齐全的一份即
		朗读；不足十档不读半截，抓满仍不齐报“没读到五档
		盘口”。每档朗读价格与数量（1.1 实测后用户定：只报
		数量听不出档位价，须带价格）；不读委比。纯只读：
		不缓存、不请求重绘。
		"""
		for attempt in range(6):
			grid = self._captureGridSafe()
			if grid is not None:
				found = self._quote5Quantities(grid)
				log.debug(
					"liuTools: 五档盘口第 %d 次抓到 %d 档"
					% (attempt + 1, len(found))
				)
				if len(found) >= len(QUOTE5_LEVELS):
					sells = "，".join(
						"%s %s %s手" % (lv, found[lv][0], found[lv][1])
						for lv in QUOTE5_LEVELS[:5]
					)
					buys = "，".join(
						"%s %s %s手" % (lv, found[lv][0], found[lv][1])
						for lv in QUOTE5_LEVELS[5:]
					)
					speech = "%s；%s" % (sells, buys)
					log.info("liuTools: 五档盘口 %s" % speech)
					_cancelSpeechSafe()
					ui.message(speech)
					return
			if attempt < 5:
				time.sleep(0.6)
		# 兜底（1.6.1，用户定）：重抓六次仍不齐时，用工作网格
		# 里保留的丰富态盘口朗读（与 2/8 整行朗读同源），
		# 挂单可能是几秒前的；同页才用，防串股
		work = getattr(self, "_workGrid", None)
		pageKey = self._pageKey()
		log.info(
			"liuTools: 五档盘口兜底检查 工作网格=%s 页匹配=%s"
			% (
				"%d行" % len(work.rows) if work is not None else "无",
				pageKey == getattr(self, "_gridPageKey", None),
			)
		)
		if (
			work is not None
			and pageKey is not None
			and pageKey == getattr(self, "_gridPageKey", None)
		):
			found = self._quote5Quantities(work)
			log.info("liuTools: 五档盘口兜底找到 %d 档" % len(found))
			if not found:
				hits = []
				for rowCells in work.rows:
					for c in rowCells.values():
						if "买" in c.text or "卖" in c.text:
							hits.append("%r@%d" % (c.text, c.x))
				rect = self._foregroundWindowRect()
				log.info(
					"liuTools: 盘口标签诊断 窗口=%r 含买卖格=%s"
					% (rect, "；".join(hits[:15]) or "无")
				)
			if len(found) >= len(QUOTE5_LEVELS):
				sells = "，".join(
					"%s %s %s手" % (lv, found[lv][0], found[lv][1])
					for lv in QUOTE5_LEVELS[:5]
				)
				buys = "，".join(
					"%s %s %s手" % (lv, found[lv][0], found[lv][1])
					for lv in QUOTE5_LEVELS[5:]
				)
				speech = "%s；%s" % (sells, buys)
				log.info("liuTools: 五档盘口（工作网格兜底） %s" % speech)
				_cancelSpeechSafe()
				ui.message(speech)
				return
		ui.message("没读到五档盘口")

	def _readCustomRegion(self, slot, label):
		"""读自定义区域：比例框换算回像素，连抓取框内最全一份朗读。

		只读框内文字、不走面板切分：能逐项重组的行按逐项读，
		其余整行照读；框内没读到文字有专属提示，与默认路径的
		“没读到”区分。
		"""
		entry = self._customRegions.get(slot) or {}
		props = entry.get("box")
		winRect = self._foregroundWindowRect()
		if not props or winRect is None:
			ui.message("自定义区域没有读到文字")
			return
		box = self._propsToBox(props, winRect)
		# 框边留一点余量，抵消重绘时文字位置的几像素抖动。
		# 纵向余量必须远小于行距的一半：框本身已按字高一半上
		# 下展开过，1.0 版留 ±8 时恰好把下方相邻行（行距约
		# 18px、邻行中心距框底 8px）按“平均纵坐标落框内”拉
		# 了进来（1.0 真机：给 MA 行画的区域读出了下面一行
		# 行情数据），故纵向只留 ±2（1.0.1）。
		scale = getattr(self, "_capScale", 1.0)
		padX = 16 * scale
		padY = max(2, int(2 * scale))
		box = (box[0] - padX, box[1] - padY, box[2] + padX, box[3] + padY)
		best = None
		# 指数页抓取多在 784 字中等态、右侧涨跌分布不在内，
		# 丰富态稀少（1.6.10 真机）：重试拉长到 10 次约 5 秒
		for attempt in range(4):
			grid = self._captureGridSafe()
			if grid is not None:
				groups = self._clusterChartCellGroups(grid)
				selected = self._customLinesInBox(groups, box)
				total = sum(len(s) for _y, s in selected)
				if best is None or total > best[0]:
					best = (total, selected)
				if total >= 30:
					break
			if attempt < 3:
				time.sleep(0.3)
		log.debug(
			"liuTools: 自定义区域重试结束 套=%s 框=%r 最佳字数=%s"
			% (self._regionSet, box, best[0] if best else None)
		)
		if best is None or best[0] < 30:
			# 格级兜底（1.6.7）：聚类行平均纵坐标被同线远处格
			# 拉偏时整行落框判定失败；直接取中心落框的格子
			work = getattr(self, "_workGrid", None)
			pageKey = self._pageKey()
			if (
				work is not None
				and pageKey is not None
				and pageKey == getattr(self, "_gridPageKey", None)
			):
				inside = sorted(
					(
						c
						for row in work.rows
						for c in row.values()
						if c.text.strip()
						and box[0] <= c.x <= box[2]
						and box[1] <= c.y <= box[3]
					),
					key=lambda c: (c.y, c.x),
				)
				log.info(
					"liuTools: 自定义区域格级兜底 框=%r 框内格=%s"
					% (
						box,
						"；".join(
							"%r@%d,%d" % (c.text, c.x, c.y) for c in inside[:12]
						)
						or "无",
					)
				)
				if inside:
					lines = {}
					for c in inside:
						lines.setdefault(round(c.y / (10 * scale)), []).append(c)
					selected = [
						(
							round(
								sum(c.y for c in cs) / len(cs)
							),
							"，".join(
								c.text
								for c in sorted(cs, key=lambda c: c.x)
							),
						)
						for _k, cs in sorted(lines.items())
					]
					total = sum(len(s) for _y, s in selected)
					if best is None or total > best[0]:
						best = (total, selected)
		if best is None or not best[1]:
			# 兜底（1.6.6，用户定方案一同理）：连抓四次框内
			# 无字时，用工作网格保留的丰富态取框内文字
			work = getattr(self, "_workGrid", None)
			pageKey = self._pageKey()
			if (
				work is not None
				and pageKey is not None
				and pageKey == getattr(self, "_gridPageKey", None)
			):
				selected = self._customLinesInBox(
					self._clusterChartCellGroups(work), box
				)
				if selected:
					best = (sum(len(s) for _y, s in selected), selected)
					log.info(
						"liuTools: 自定义区域[小键盘%s %s] 工作网格兜底读到 %d 行"
						% (slot, label, len(selected))
					)
		if best is None or not best[1]:
			log.info(
				"liuTools: 自定义区域[小键盘%s %s] 没读到文字" % (slot, label)
			)
			ui.message("自定义区域没有读到文字")
			return
		selected = best[1]
		log.debug(
			"liuTools: 自定义区域[小键盘%s %s] 读到 %d 行：%s"
			% (
				slot,
				label,
				len(selected),
				" | ".join(s[:24] for _y, s in selected),
			)
		)
		# 自定义区域只朗读框内实际抓到的原文，不添加标题或指标名，
		# 也不按固定指标格式重组，适配不同用户的模板与电脑。
		speechText = "；".join(text for _y, text in selected)
		_cancelSpeechSafe()
		ui.message(speechText)

	def _markCurrentLineBox(self):
		"""取当前格所在视觉行的包围框与朗读文本（画区域用）。

		返回 (像素框, 行朗读文本, 窗口矩形, 前台句柄) 或 None。
		纵向吸附整行：用聚类行组里当前格所在那一整行定框。
		"""
		grid = self._freshGrid()
		if grid is None:
			return None
		rowCells = (
			grid.rows[self._row] if 0 <= self._row < len(grid.rows) else {}
		)
		if not rowCells:
			return None
		cell = rowCells.get(self._col)
		if cell is None:
			cell = rowCells[min(rowCells)]
		groups = self._clusterChartCellGroups(grid)
		target = None
		for rowCells in groups:
			if any(c is cell for c in rowCells):
				target = rowCells
				break
		if target is None:
			bestDy = None
			for rowCells in groups:
				y = sum(c.y for c in rowCells) / len(rowCells)
				dy = abs(y - cell.y)
				if bestDy is None or dy < bestDy:
					bestDy, target = dy, rowCells
		if target is None:
			return None
		scale = self._captureScale(
			[c.y for row in grid.rows for c in row.values()]
		)
		box = self._lineBoxFromCells(target, scale, anchorX=cell.x)
		speak = "，".join(
			c.text
			for c in sorted(target, key=lambda c: c.x)
			if box[0] <= c.x <= box[2]
		)
		winRect = self._foregroundWindowRect()
		try:
			fg = api.getForegroundObject()
			hwnd = fg.windowHandle if fg is not None else None
		except Exception:
			hwnd = None
		if winRect is None or not hwnd:
			return None
		return (box, speak, winRect, hwnd)

	@script(
		description="自定义区域：把当前格所在行设为区域起点",
		category=CATEGORY,
		gestures=["kb:NVDA+shift+numpadDivide"],
	)
	def script_markRegionStart(self, gesture):
		self._actionBeep()
		try:
			# 选键进行中按设起点 = 取消这次画区域
			if self._pendingRegion is not None:
				self._pendingRegion = None
				ui.message("已取消画区域")
				return
			# 删除状态中按设起点 = 取消删除状态
			if self._deleteMode:
				self._deleteMode = False
				ui.message("已取消删除")
				return
			if not self._mode:
				ui.message("请先开启行列浏览模式并把光标移到目标行")
				return
			if not self._isTongdaxinForeground():
				ui.message("请先切换到通达信分析图")
				return
			got = self._markCurrentLineBox()
			if got is None:
				ui.message("没有读到当前行，请重试")
				return
			box, speak, winRect, hwnd = got
			self._markStart = {
				"box": box,
				"winRect": winRect,
				"hwnd": hwnd,
				"summary": speak,
			}
			log.info(
				"liuTools: 自定义区域已设起点 %r 框=%s" % (speak[:40], box)
			)
			_cancelSpeechSafe()
			ui.message("已设起点：%s" % speak[:40])
		except Exception:
			log.error("liuTools: 设区域起点出错", exc_info=True)
			ui.message("设起点出错")

	@script(
		description="自定义区域：把当前格所在行设为区域终点并选择快捷键",
		category=CATEGORY,
		gestures=["kb:NVDA+shift+numpadMultiply"],
	)
	def script_markRegionEnd(self, gesture):
		self._actionBeep()
		try:
			# 选键进行中再按设终点 = 重播选键提示
			if self._pendingRegion is not None:
				ui.message(
					"区域已画好，请按 NVDA+Shift 加小键盘1到9选要绑定的"
					"键，按设起点键取消"
				)
				return
			if not self._mode:
				ui.message("请先开启行列浏览模式并把光标移到目标行")
				return
			if not self._isTongdaxinForeground():
				ui.message("请先切换到通达信分析图")
				return
			if self._markStart is None:
				ui.message("请先设起点")
				return
			got = self._markCurrentLineBox()
			if got is None:
				ui.message("没有读到当前行，请重试")
				return
			box, speak, winRect, hwnd = got
			start = self._markStart
			if hwnd != start["hwnd"]:
				self._markStart = None
				ui.message("窗口已切换，请重新设起点")
				return
			# 起终点各自按其当时的窗口矩形换算成比例，再取并集：
			# 中途窗口挪动/改大小也不怕
			p0 = self._boxToProps(start["box"], start["winRect"])
			p1 = self._boxToProps(box, winRect)
			props = [
				min(p0[0], p1[0]),
				min(p0[1], p1[1]),
				max(p0[2], p1[2]),
				max(p0[3], p1[3]),
			]
			# 摘要取纵向靠上的那一行的文本
			summary = (start["summary"] if p0[1] <= p1[1] else speak)[:40]
			self._markStart = None
			# 进入选键状态：下一次区域键（小键盘1..9）即选定的槽位，
			# 按设起点键取消（纯语音交互，不弹窗）；绑到已有自定义
			# 的键即覆盖，这就是修改区域的办法（0.1.28 起无单独
			# 的修改流程）
			self._deleteMode = False
			self._pendingRegion = {"props": props, "summary": summary}
			_cancelSpeechSafe()
			ui.message(
				"区域已画好：%s。请按 NVDA+Shift 加小键盘1到9选要绑定的"
				"键，按设起点键取消" % summary
			)
		except Exception:
			log.error("liuTools: 设区域终点出错", exc_info=True)
			ui.message("设终点出错")

	@script(
		description="自定义区域综述与删除：单击朗读已绑定的自定义区域，"
		"长按进入删除状态（进入后按区域键删除该键的区域，再按本键取消）",
		category=CATEGORY,
		gestures=["kb:NVDA+shift+numpadPlus"],
	)
	def script_regionOverview(self, gesture):
		# 按键流处理（与监视综述键同一套判定）：单击排定 120 毫秒
		# 后执行；按住满 600 毫秒判长按、进入删除状态。通达信
		# 辅助 1.0 起本键取代原 NVDA+Shift+Q 的删除入口。
		now = time.time()
		if self._rgLatched:
			self._rgLastInvoke = now
			self._armRgUnlatch()
			return
		if not self._rgPressStart or now - self._rgLastInvoke > 0.35:
			# 新一轮按键：本轮单击尚未执行、长按重新计时
			self._rgPressStart = now
			self._rgClickDone = False
			self._rgCancelledDelete = False
		self._rgLastInvoke = now
		if (now - self._rgPressStart) >= LONG_PRESS_MS / 1000.0:
			if self._rgPending is not None:
				try:
					self._rgPending.Stop()
				except Exception:
					pass
				self._rgPending = None
			self._rgPressStart = 0.0
			self._rgLatched = True
			self._armRgUnlatch()
			# 本轮单击刚取消了删除状态时，长按不再重新进入
			if not self._rgCancelledDelete:
				self._regionPlusLongPress()
			return
		if self._rgClickDone:
			return
		self._rgClickDone = True
		self._rgPending = wx.CallLater(120, self._executeRegionOverview)

	def _armRgUnlatch(self):
		if self._rgHoldLater is not None:
			try:
				self._rgHoldLater.Stop()
			except Exception:
				pass
		self._rgHoldLater = wx.CallLater(600, self._unlatchRg)

	def _unlatchRg(self):
		self._rgHoldLater = None
		self._rgLatched = False
		# 松开后补播报长按存下的语音（进入删除状态等）：按住期间
		# 直接播报会被键盘连发吞掉，真机 1.0 实测证实（16:17 日志）
		text = getattr(self, "_rgSpeechOnRelease", None)
		self._rgSpeechOnRelease = None
		if text:
			_cancelSpeechSafe()
			ui.message(text)

	def _regionBindingsDesc(self):
		"""已绑定自定义区域的清单文字（区域综述与删除提示共用）。"""
		return "、".join(
			"小键盘%s %s（%s）"
			% (
				s,
				SLOT_LABELS[s],
				self._customRegions[s].get("summary", "")[:20],
			)
			for s in sorted(self._customRegions)
		)

	def _executeRegionOverview(self):
		"""区域加号键单击：删除状态中＝取消删除；否则朗读区域综述。"""
		self._rgPending = None
		self._actionBeep()
		try:
			# 选键待完成时单击：只提示完成选键，不动其他状态
			if self._pendingRegion is not None:
				ui.message(
					"请先完成选键：按 NVDA+Shift 加小键盘1到9绑定，"
					"或按设起点键取消"
				)
				return
			# 删除状态中单击 = 取消删除状态
			if self._deleteMode:
				self._deleteMode = False
				self._rgCancelledDelete = True
				ui.message("已取消删除")
				return
			if not self._customRegions:
				ui.message("还没有自定义区域，九个键都是默认；小键盘8是五档盘口")
				return
			text = "自定义区域综述。已绑定 %d 个：%s。" % (
				len(self._customRegions),
				self._regionBindingsDesc(),
			)
			if "8" not in self._customRegions:
				text += "小键盘8未绑定，走默认五档盘口。"
			log.info("liuTools: 区域综述 %s" % text)
			_cancelSpeechSafe()
			ui.message(text)
		except Exception:
			log.error("liuTools: 区域综述出错", exc_info=True)
			ui.message("区域综述出错")

	def _regionPlusLongPress(self):
		"""区域加号键长按：进入删除状态（清单在松开后播报）。

		删除状态中长按与单击一致、只取消删除；选键待完成时只提示。
		语音一律先存 _rgSpeechOnRelease、由 _unlatchRg 在松开后
		播报：1.0 真机实测按住期间直接播报会被键盘连发吞掉，
		用户听不到删除清单（2026-12-01 16:17 日志）。
		"""
		try:
			if self._pendingRegion is not None:
				_beep(ACTION_BEEP_HZ, ACTION_BEEP_MS)
				self._rgSpeechOnRelease = (
					"请先完成选键：按 NVDA+Shift 加小键盘1到9绑定，"
					"或按设起点键取消"
				)
				return
			if self._deleteMode:
				_beep(ACTION_BEEP_HZ, ACTION_BEEP_MS)
				self._deleteMode = False
				self._rgSpeechOnRelease = "已取消删除"
				return
			if not self._customRegions:
				_beep(ACTION_BEEP_HZ, ACTION_BEEP_MS)
				self._rgSpeechOnRelease = "还没有自定义区域，九个键都是默认"
				return
			# 进入删除状态：下一次区域键即删除该键的区域（0.1.28
			# 用户定案）；取消改按加号键（单击或长按均可）
			self._deleteMode = True
			_beep(1200, 150)
			self._rgSpeechOnRelease = (
				"删除自定义区域。已绑定：%s。"
				"按 NVDA+Shift 加小键盘1到9，删除对应键的区域；"
				"再按一次加号键取消" % self._regionBindingsDesc()
			)
			log.info("liuTools: 长按加号键进入区域删除状态")
		except Exception:
			log.error("liuTools: 进入区域删除状态出错", exc_info=True)
			self._rgSpeechOnRelease = "删除区域出错"


	@script(
		description="分析图：朗读当日开高低收数据行",
		category=CATEGORY,
		gestures=[CHART_REGION_GESTURES["ohlc"]],
	)
	def script_readAnalysisChart(self, gesture):
		"""朗读光标所在日期的开、高、低、收数据行。

		沿革：0.1.6 引入时是 NVDA+Shift+K“关键行一次全读”；0.1.9
		改为只读当日数据行；0.1.12 按键统一到 NVDA+Shift+小键盘7，
		NVDA+Shift+K 取消。
		"""
		self._readChartRegion("ohlc", "开高低收数据行")

	@script(
		description="分析图：朗读顶部数据（信息行与开高低收）",
		category=CATEGORY,
		gestures=[CHART_REGION_GESTURES["top"]],
	)
	def script_readChartTop(self, gesture):
		self._readChartRegion("top", "顶部数据")

	@script(
		description="分析图：朗读主图指标行（按位置，读图上实际标题）",
		category=CATEGORY,
		gestures=[CHART_REGION_GESTURES["main"]],
	)
	def script_readChartMain(self, gesture):
		self._readChartRegion("main", PANE_LABELS["main"])

	@script(
		description="分析图：朗读副图一（按位置，读图上实际标题）",
		category=CATEGORY,
		gestures=[CHART_REGION_GESTURES["sub1"]],
	)
	def script_readChartSub1(self, gesture):
		self._readChartRegion("sub1", PANE_LABELS["sub1"])

	@script(
		description="分析图：朗读副图二（按位置，读图上实际标题）",
		category=CATEGORY,
		gestures=[CHART_REGION_GESTURES["sub2"]],
	)
	def script_readChartSub2(self, gesture):
		self._readChartRegion("sub2", PANE_LABELS["sub2"])

	@script(
		description="分析图：朗读副图三（按位置，读图上实际标题）",
		category=CATEGORY,
		gestures=[CHART_REGION_GESTURES["sub3"]],
	)
	def script_readChartSub3(self, gesture):
		self._readChartRegion("sub3", PANE_LABELS["sub3"])

	@script(
		description="分析图：朗读副图四（按位置，读图上实际标题）",
		category=CATEGORY,
		gestures=[CHART_REGION_GESTURES["sub4"]],
	)
	def script_readChartSub4(self, gesture):
		self._readChartRegion("sub4", PANE_LABELS["sub4"])

	@script(
		description="分析图：朗读五档盘口十档价格与挂单数量",
		category=CATEGORY,
		gestures=[CHART_REGION_GESTURES["quote5"]],
	)
	def script_readChartQuote5(self, gesture):
		self._readChartRegion("quote5", "五档盘口")

	@script(
		description="自定义区域：小键盘9（无默认区域，绑自定义区域后读框内文字）",
		category=CATEGORY,
		gestures=[CHART_REGION_GESTURES["slot9"]],
	)
	def script_readChartSlot9(self, gesture):
		self._readChartRegion("slot9", "区域9")

	def _dumpGridTail(self, grid, tailRows=6):
		"""诊断：把网格最后几行逐格写进日志（文字＋中心坐标）。"""
		try:
			start = max(0, len(grid.rows) - tailRows)
			for r in range(start, len(grid.rows)):
				cells = grid.rows[r]
				parts = []
				for c in sorted(cells):
					cell = cells[c]
					parts.append("%r@(%d,%d)" % (cell.text, cell.x, cell.y))
				log.debug("liuTools: 网格第%d行 %s" % (r, " ".join(parts)))
		except Exception:
			log.error("liuTools: 网格尾行转储失败", exc_info=True)

	def _bindModeGestures(self):
		bound = 0
		for gestureId, scriptName in MODE_GESTURES.items():
			try:
				self.bindGestures({gestureId: scriptName})
				bound += 1
			except Exception:
				log.error(
					"liuTools: 模式按键绑定失败 %s -> %s" % (gestureId, scriptName),
					exc_info=True,
				)
		log.info("liuTools: 模式按键已绑定 %d/%d 个" % (bound, len(MODE_GESTURES)))

	def _unbindModeGestures(self):
		for gestureId in MODE_GESTURES:
			try:
				self.removeGestureBinding(gestureId)
			except Exception:
				log.error("liuTools: 模式按键解绑失败 %s" % gestureId, exc_info=True)

	# ------------------------------------------------------------------
	# 实时抓取网格
	# ------------------------------------------------------------------
	@staticmethod
	def _describeObj(obj):
		if obj is None:
			return "无"
		try:
			return "name=%r class=%s role=%s hwnd=%s" % (
				obj.name,
				getattr(obj, "windowClassName", "?"),
				getattr(obj, "role", "?"),
				getattr(obj, "windowHandle", "?"),
			)
		except Exception:
			return "（对象信息读取失败）"

	def _textInfoCandidates(self):
		fg = api.getForegroundObject()
		focus = api.getFocusObject()
		chain = []
		obj = focus
		depth = 0
		while obj is not None and depth < 16:
			try:
				tiCls = getattr(obj, "TextInfo", None)
				if isinstance(tiCls, type) and issubclass(
					tiCls, displayModel.DisplayModelTextInfo
				):
					chain.append((depth, obj))
			except Exception:
				pass
			try:
				obj = obj.simpleParent
			except Exception:
				break
			depth += 1
		if chain:
			depth0, obj0 = chain[0]
			try:
				yield "焦点祖先%d层" % depth0, obj0.makeTextInfo(
					textInfos.POSITION_ALL
				)
			except Exception:
				pass
			if len(chain) > 1:
				depthN, objN = chain[-1]
				try:
					yield "焦点最外祖先%d层" % depthN, objN.makeTextInfo(
						textInfos.POSITION_ALL
					)
				except Exception:
					pass
		if fg is not None:
			try:
				ti = fg.makeTextInfo(textInfos.POSITION_ALL)
				if isinstance(ti, displayModel.DisplayModelTextInfo):
					yield "前台对象", ti
			except Exception:
				pass
		if fg is not None:
			try:
				yield "前台直构", displayModel.DisplayModelTextInfo(
					fg, textInfos.POSITION_ALL
				)
			except Exception:
				pass
		if focus is not None and focus is not fg:
			try:
				yield "焦点直构", displayModel.DisplayModelTextInfo(
					focus, textInfos.POSITION_ALL
				)
			except Exception:
				pass

	def _childWindowCandidates(self, fg):
		try:
			rootHwnd = fg.windowHandle
		except Exception:
			return []
		if not rootHwnd:
			return []
		hwnds = []

		def _cb(hwnd, _lp):
			hwnds.append(hwnd)
			return True

		try:
			cbType = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
			cb = cbType(_cb)
			_user32.EnumChildWindows(rootHwnd, cb, 0)
		except Exception:
			return []
		from NVDAObjects.window import Window

		found = []
		for hwnd in hwnds:
			try:
				if not _user32.IsWindowVisible(hwnd):
					continue
				rect = wintypes.RECT()
				if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
					continue
				area = (rect.right - rect.left) * (rect.bottom - rect.top)
				if area >= 300 * 200:
					found.append((area, hwnd))
			except Exception:
				continue
		found.sort(key=lambda t: -t[0])
		out = []
		for i, (area, hwnd) in enumerate(found[:6]):
			try:
				out.append(("子窗口%d" % i, Window(windowHandle=hwnd)))
			except Exception:
				continue
		return out

	def _chunkCenter(self, ti, start, length):
		try:
			r1 = ti._getBoundingRectFromOffset(start)
			r2 = ti._getBoundingRectFromOffset(start + length - 1)
			return (
				(r1.left + r2.left + r2.width) // 2,
				(r1.top + r2.top + r2.height) // 2,
				max(r1.height, r2.height),
			)
		except Exception:
			pass
		try:
			sub = ti.copy()
			sub.collapse()
			if sub.move(textInfos.UNIT_CHARACTER, start) != start:
				return None
			if sub.move(textInfos.UNIT_CHARACTER, length, endPoint="end") != length:
				return None
			rects = sub.boundingRects
			if not rects:
				return None
			r = rects[0]
			return (r.left + r.width // 2, r.top + r.height // 2, r.height)
		except Exception:
			return None

	def _captureGridSafe(self):
		start = time.time()
		try:
			grid = self._captureGrid()
		except Exception:
			log.error("liuTools: 抓取网格时出错", exc_info=True)
			return None
		elapsed = int((time.time() - start) * 1000)
		if grid is None:
			log.info("liuTools: 本次抓取为空。%s" % getattr(self, "_lastStats", ""))
		elif elapsed > 400:
			log.debug("liuTools: 本次抓取耗时 %dms。%s" % (elapsed, getattr(self, "_lastStats", "")))
		if grid is not None:
			self._capScale = self._captureScale(
				[c.y for row in grid.rows for c in row.values()]
			)
			rc = len(grid.rows)
			prev = getattr(self, "_lastRowCount", None)
			if prev is not None and rc != prev:
				log.debug(
					"liuTools: 行数变化 %d -> %d。%s"
					% (prev, rc, getattr(self, "_lastStats", ""))
				)
			self._lastRowCount = rc
		return grid

	def _sweepCandidates(self):
		fg = api.getForegroundObject()
		focus = api.getFocusObject()
		try:
			fgHwnd = fg.windowHandle if fg is not None else None
		except Exception:
			fgHwnd = None
		stats = [
			"前台[%s]" % self._describeObj(fg),
			"焦点[%s]" % self._describeObj(focus),
		]
		state = {"ti": None, "full": "", "score": 0, "len": 0, "label": ""}

		def consider(label, cand):
			try:
				text = cand.text
			except Exception:
				stats.append("%s:取文字异常" % label)
				return
			n = len(text) if text else 0
			stats.append("%s:%d字" % (label, n))
			if not (text and text.strip()):
				return
			score = n
			if (
				getattr(self, "_preferredHwnd", None) == fgHwnd
				and getattr(self, "_preferredLabel", "") == label
			):
				score = n * 2
			if score > state["score"]:
				state.update(ti=cand, full=text, score=score, len=n, label=label)

		for label, cand in self._textInfoCandidates():
			consider(label, cand)
		if state["len"] < 300 and fg is not None:
			for label, dobj in self._childWindowCandidates(fg):
				try:
					consider(label, dobj.makeTextInfo(textInfos.POSITION_ALL))
				except Exception:
					pass
		stats.append("选用:%s" % (state["label"] or "无"))
		if state["ti"] is not None and state["len"] >= 1500:
			self._preferredHwnd = fgHwnd
			self._preferredLabel = state["label"]
		return state["ti"], state["full"], "；".join(stats), state["label"], state["len"]

	def _captureGrid(self):
		ti, full, statsText, bestLabel, bestLen = self._sweepCandidates()
		self._lastStats = statsText
		self._lastCaptureLen = bestLen
		if ti is None:
			return None
		rawRows = self._extractRawRows(ti, full)
		if rawRows is None:
			return None
		rowsList = [sorted(r, key=lambda c: c.x) for r in rawRows if r]
		if not rowsList:
			return None
		# 行序一律按纵坐标从上到下（0.1.29）：抓取原文的行序在
		# 分析图页会随抓取翻覆而重排（同一行一会儿是第 2 行、
		# 一会儿是第 30 行），行号若跟着原文走，按 6 走格会
		# 跳到别的行、下面的副图行也够不着。按纵坐标排序后
		# 行号＝空间位置，翻覆时同一行的行号基本不变；列表页
		# 原文行序本就是从上到下，排序无影响。
		rowsList.sort(key=lambda r: sum(c.y for c in r) / len(r))
		header = None
		nameCol = None
		for row in rowsList:
			texts = [c.text for c in row]
			if "名称" in texts:
				header = row
				nameCol = texts.index("名称")
				break
		if header is None:
			maxCells = max(len(r) for r in rowsList)
			if maxCells >= 3:
				for row in rowsList[:3]:
					if len(row) >= 3 and len(row) >= 0.8 * maxCells:
						header = row
						break
		headerIdx = rowsList.index(header) if header is not None else None
		if header is not None:
			centers = [c.x for c in header]
			ncols = len(centers)
			rows = [
				self._assignRowToCols(row, centers) for row in rowsList
			]
			return _Grid(rows, nameCol, ncols, anchored=True, headerRowIdx=headerIdx)
		ncols = max(len(r) for r in rowsList)
		rows = [{i: c for i, c in enumerate(row)} for row in rowsList]
		return _Grid(rows, None, ncols)

	def _extractRawRows(self, ti, full):
		base = self._lastStats
		best = None

		def offer(name, rows, stats):
			nonlocal best
			if not rows:
				return
			cells = sum(len(r) for r in rows)
			chars = sum(len(c.text) for r in rows for c in r)
			if best is None or (cells, chars) > (best[0], best[1]):
				best = (cells, chars, name, rows, stats)

		lines = None
		try:
			lines = list(ti.getTextInChunks(textInfos.UNIT_LINE))
		except Exception:
			log.error("liuTools: 方法A分行失败", exc_info=True)
		chunks = None
		if lines is not None:
			try:
				chunks = list(ti.getTextInChunks(displayModel.UNIT_DISPLAYCHUNK))
			except Exception:
				log.error("liuTools: 方法A分块失败", exc_info=True)
		self._lastChunkRatio = 1.0
		if lines is not None and chunks is not None:
			self._lastStats = base
			rows = self._rowsFromLinesChunks(ti, full, lines, chunks)
			offer("A(接口)", rows, self._lastStats)
		bNote = ""
		if best is None or self._lastChunkRatio < 0.98:
			self._lastStats = base
			rows = self._rowsFromStoryOffsets(ti, full)
			if rows:
				bNote = "；B格数=%d" % sum(len(r) for r in rows)
			else:
				bNote = "；B无结果"
			offer("B(偏移)", rows, self._lastStats)
		if best is not None:
			self._lastStats = best[4] + "；切分方法=%s 格数=%d 覆盖=%d字%s" % (
				best[2],
				best[0],
				best[1],
				bNote,
			)
			return best[3]
		self._lastStats = base
		rows = self._rowsFromGeometry(ti, full)
		if rows is not None:
			self._lastStats += "；切分方法=C(几何)"
			return rows
		return None

	def _rowsFromLinesChunks(self, ti, full, lines, chunks):
		lineStarts = []
		pos = 0
		for ln in lines:
			lineStarts.append(pos)
			pos += len(ln)
		rawRows = [[] for _ in lines]
		pos = 0
		foundCount = 0
		centerCount = 0
		for chunk in chunks:
			if not chunk.strip():
				continue
			idx = full.find(chunk, pos)
			if idx < 0:
				idx = full.find(chunk)
			if idx < 0:
				continue
			foundCount += 1
			# 保持 pos 单调不减，防止退回全文开头匹配后把后续块拖到前面行
			if idx + len(chunk) > pos:
				pos = idx + len(chunk)
			stripped = chunk.strip()
			lskip = len(chunk) - len(chunk.lstrip())
			visIdx = idx + lskip
			li = bisect.bisect_right(lineStarts, visIdx) - 1
			if li < 0 or li >= len(lines):
				continue
			center = self._chunkCenter(ti, visIdx, len(stripped))
			if center is None:
				continue
			centerCount += 1
			rawRows[li].append(
				_Cell(chunk.strip(), center[0], center[1], center[2])
			)
		if chunks:
			self._lastChunkRatio = foundCount / float(len(chunks))
		self._lastStats += "；行数=%d 块数=%d 定位成功=%d 坐标成功=%d" % (
			len(lines),
			len(chunks),
			foundCount,
			centerCount,
		)
		if any(rawRows):
			return rawRows
		return None

	def _rowsFromStoryOffsets(self, ti, full):
		try:
			fieldsAndRects = ti._storyFieldsAndRects
			lineEnds = list(fieldsAndRects[2])
			chunkEnds = list(fieldsAndRects[3])
		except Exception:
			log.error("liuTools: 方法B读取偏移失败", exc_info=True)
			return None
		if not lineEnds or lineEnds[-1] != len(full):
			self._lastStats += "；B偏移校验不过(行尾=%s,全文=%d)" % (
				lineEnds[-1] if lineEnds else None,
				len(full),
			)
			return None
		lines = []
		prev = 0
		for e in lineEnds:
			lines.append(full[prev:e])
			prev = e
		if chunkEnds and chunkEnds[-1] == len(full):
			chunks = []
			prev = 0
			for e in chunkEnds:
				chunks.append(full[prev:e])
				prev = e
		else:
			chunks = list(lines)
		return self._rowsFromLinesChunks(ti, full, lines, chunks)

	def _rowsFromGeometry(self, ti, full):
		chars = []
		for i, ch in enumerate(full):
			if ch in "\r\n":
				continue
			try:
				r = ti._getBoundingRectFromOffset(i)
			except Exception:
				continue
			chars.append((ch, r.left, r.top, r.left + r.width, r.top + r.height))
		if not chars:
			self._lastStats += "；C逐字矩形为空"
			return None
		lines = []
		cur = []
		curCenter = None
		for c in chars:
			center = (c[2] + c[4]) / 2.0
			height = max(1, c[4] - c[2])
			if curCenter is None or abs(center - curCenter) <= height * 0.6:
				cur.append(c)
				n = len(cur)
				curCenter = center if n == 1 else (curCenter * (n - 1) + center) / n
			else:
				lines.append(cur)
				cur = [c]
				curCenter = center
		if cur:
			lines.append(cur)
		rawRows = []
		for line in lines:
			row = []
			chunkChars = [line[0]]
			for prevC, c in zip(line, line[1:]):
				gap = c[1] - prevC[3]
				threshold = max(4, int((prevC[4] - prevC[2]) * 0.35))
				if gap > threshold:
					row.append(self._cellFromChars(chunkChars))
					chunkChars = [c]
				else:
					chunkChars.append(c)
			row.append(self._cellFromChars(chunkChars))
			row = [cell for cell in row if cell.text]
			if row:
				rawRows.append(row)
		self._lastStats += "；C行数=%d" % len(rawRows)
		return rawRows or None

	@staticmethod
	def _cellFromChars(chunkChars):
		text = "".join(c[0] for c in chunkChars).strip()
		left = min(c[1] for c in chunkChars)
		right = max(c[3] for c in chunkChars)
		top = min(c[2] for c in chunkChars)
		bottom = max(c[4] for c in chunkChars)
		return _Cell(
			text, (left + right) // 2, (top + bottom) // 2, bottom - top
		)

	# ------------------------------------------------------------------
	# 朗读与位置辅助
	# ------------------------------------------------------------------
	def _speakCell(self, grid, row, col, interrupt=True, withTitle=False):
		cell = grid.cell(row, col)
		self._rowKey = grid.rowSignature(row)
		_rowCells = grid.rows[row] if 0 <= row < len(grid.rows) else {}
		self._rowY = (
			sum(c.y for c in _rowCells.values()) / len(_rowCells)
			if _rowCells
			else None
		)
		if cell is not None:
			self._lastPoint = (cell.x, cell.y)
			self._colX = cell.x
			if cell.text:
				# 无数据格是“--”，合成器读不出声（1.8.1 走列
				# 诊断实锤：市盈率横杠行一片静默），读作“无”
				speak = (
					"无"
					if cell.text.strip() in ("--", "—", "–", "-")
					else cell.text
				)
				# 列标题（1.7.3 起 4/6，1.7.4 起 9/3 不读标题，用户定）：按列
				# 浏览有效，先读内容、再读该列标题；抓不到表头
				# 或标题与内容相同则只读内容
				_htexts = (
					[c.text for c in grid.rows[grid.headerRowIdx].values()]
					if withTitle and grid.headerRowIdx is not None
					else []
				)
				if withTitle and ("名称" in _htexts or "代码" in _htexts):
					hcell = grid.cell(grid.headerRowIdx, col)
					if (
						hcell is not None
						and hcell.text
						and hcell.text.strip() != cell.text.strip()
					):
						# 百分号不读（1.7.4，用户定）：涨幅%、换手%
						# 读作“-1.64，涨幅”“3.39，换手”。表头里
						# 百分号可能被抓成独立一格占了本列（1.7.4
						# 真机：只读数值没读标题），标题去百分号后
						# 为空时向左邻列找标题文字
						_title = (
							hcell.text.replace("%", "")
							.replace("[", "")
							.replace("]", "")
							.replace("(", "")
							.replace(")", "")
							.strip()
						)
						# 市盈[动] 这类表头可能被抓成“市盈”加“[动]”
						# 两格，本列只剩“动”（1.7.5 真机反馈没读
						# 市盈率）：标题只剩一字时拼上左邻列
						# 实测本列是“市盈”、右邻是“[动]”，标题
						# 缺“动”字：右邻带方括号就拼上（1.7.7）
						_rc = grid.cell(grid.headerRowIdx, col + 1)
						if _rc is not None and "[" in _rc.text:
							_t = (
								_rc.text.replace("%", "")
								.replace("[", "")
								.replace("]", "")
								.strip()
							)
							if _t and len(_t) <= 2 and _t not in _title:
								_title = _title + _t
						if len(_title) == 1:
							_nc = grid.cell(grid.headerRowIdx, col - 1)
							if _nc is not None:
								_t = (
									_nc.text.replace("%", "")
									.replace("[", "")
									.replace("]", "")
									.strip()
								)
								if _t and not _looksNumeric(_t):
									_title = _t + _title
						if not _title:
							for _dc in (-1, 1, -2, 2):
								_nc = grid.cell(grid.headerRowIdx, col + _dc)
								if _nc is not None:
									_t = _nc.text.replace("%", "").replace("[", "").replace("]", "").replace("(", "").replace(")", "").strip()
									if _t and not _looksNumeric(_t):
										_title = _t
										break
						# 市盈(动) 被抓成 市盈/(/动/) 四格，值列
						# 落在“(”格（1.7.8 诊断实锤）：标题取左邻
						# 市盈后，再拼右邻单字“动”
						_rc = grid.cell(grid.headerRowIdx, col + 1)
						if _title and _rc is not None:
							_t = _rc.text.strip()
							if len(_t) == 1 and _t not in _title and not _looksNumeric(_t):
								_title = _title + _t
						# 数值右对齐时可能落进“动”格，标题只剩
						# 单字（1.7.9 真机：只读一个动）：向左找
						# 两字以上表头拼在前面，如市盈+动
						if len(_title) == 1:
							for _dc in (-1, -2, -3):
								_nc = grid.cell(grid.headerRowIdx, col + _dc)
								if _nc is not None:
									_t = _nc.text.strip().strip("()（）[]%")
									if len(_t) >= 2 and not _looksNumeric(_t):
										_title = _t + _title
										break
						if _title:
							speak = "%s，%s" % (
								speak.strip().rstrip("%"),
								_title,
							)
				log.debug("liuTools: 读[%d,%d]=%r" % (row, col, speak))
				if interrupt:
					_cancelSpeechSafe()
				ui.message(speak)
		else:
			self._lastPoint = None

	def _speakRowName(self, grid, row, interrupt=True):
		name = grid.rowName(row)
		if name and grid.nameCol is not None and _looksNumeric(name):
			for ci in sorted(grid.rows[row]):
				t = grid.rows[row][ci].text
				if t and not _looksNumeric(t):
					name = t
					break
		self._rowKey = grid.rowSignature(row)
		_rowCells = grid.rows[row] if 0 <= row < len(grid.rows) else {}
		self._rowY = (
			sum(c.y for c in _rowCells.values()) / len(_rowCells)
			if _rowCells
			else None
		)
		cell = grid.cell(row, self._firstCol(grid, row))
		if cell is not None:
			self._lastPoint = (cell.x, cell.y)
			self._colX = cell.x
		if name:
			speak = name
			if getattr(self, "_readWholeRow", True) and _rowCells:
				parts = [
					c.text.strip()
					for c in sorted(_rowCells.values(), key=lambda c: c.x)
					if c.text and c.text.strip()
				]
				if parts:
					speak = "，".join(parts)
			log.debug("liuTools: 读行名[%d]=%r" % (row, speak))
			if interrupt:
				_cancelSpeechSafe()
			ui.message(speak)

	@staticmethod
	def _firstCol(grid, row):
		cells = grid.rows[row]
		return min(cells) if cells else 0

	@staticmethod
	def _lastCol(grid, row):
		cells = grid.rows[row]
		return max(cells) if cells else 0

	def _clampState(self, grid):
		self._row = max(0, min(self._row, len(grid.rows) - 1))
		self._col = max(0, min(self._col, grid.ncols - 1))

	def _rowIndexByY(self, grid):
		"""按上次所在行的纵坐标，在新网格里找纵坐标最接近的行。

		图页抓取翻覆时行的文字组成会变、签名可能对不上，但
		同一行的纵坐标不变，这是最后的定位兜底（0.1.29）。
		"""
		rowY = getattr(self, "_rowY", None)
		if rowY is None or not grid.rows:
			return None
		scale = self._captureScale(
			[c.y for row in grid.rows for c in row.values()]
		)
		cand = None
		candDist = None
		for i in range(len(grid.rows)):
			cells = grid.rows[i]
			if not cells:
				continue
			meanY = sum(c.y for c in cells.values()) / len(cells)
			d = abs(meanY - rowY)
			if candDist is None or d < candDist:
				cand, candDist = i, d
		if cand is not None and candDist <= 12 * scale:
			return cand
		return None

	def _relocate(self, grid):
		best = None
		if self._rowKey:
			for i in range(len(grid.rows)):
				if grid.rowSignature(i) == self._rowKey:
					if best is None or abs(i - self._row) < abs(best - self._row):
						best = i
		if best is not None and abs(best - self._row) > 4:
			# 签名对上的行离得太远：多半是碎片行撞车（实测
			# '↑|↑' 这种只有箭头的行签名在十几行外对上，把人
			# 从第 6 行拽到第 16 行）。只有纵坐标能佐证时才
			# 采信远处那一行；佐证不了就宁可留在原行不动
			# （0.1.30 改，原先无佐证也照拽）。
			yBest = self._rowIndexByY(grid)
			best = yBest
		if best is None:
			best = self._rowIndexByY(grid)
		if best is not None and best != self._row:
			log.debug(
				"liuTools: 行锚定 %d -> %d（%r）" % (self._row, best, self._rowKey)
			)
			self._row = best
		self._clampState(grid)
		if self._colX is not None:
			scaleX = getattr(self, "_capScale", 1.0)
			cell = grid.cell(self._row, self._col)
			if cell is None or abs(cell.x - self._colX) > 60 * scaleX:
				rowCells = grid.rows[self._row]
				if rowCells:
					self._col = min(
						rowCells, key=lambda c: abs(rowCells[c].x - self._colX)
					)

	@staticmethod
	def _pageClass(name):
		if not name:
			return ""
		m = _PAGE_CLASS_RE.search(name)
		if m:
			cls = m.group(1).strip()
			if cls:
				return cls
		return name

	def _pageKey(self):
		try:
			fg = api.getForegroundObject()
			if fg is None:
				return None
			return (fg.windowHandle, fg.name)
		except Exception:
			return None

	def _adoptGrid(self, grid, pageKey):
		self._gridPageKey = pageKey
		self._workGrid = grid
		self._workLen = getattr(self, "_lastCaptureLen", 0)
		self._poorStreak = 0

	def _freshGrid(self):
		grid = self._captureGridSafe()
		pageKey = self._pageKey()
		if grid is None:
			if pageKey is not None and pageKey == getattr(self, "_gridPageKey", None):
				return getattr(self, "_workGrid", None)
			return None
		if pageKey != getattr(self, "_gridPageKey", None):
			oldPageKey = getattr(self, "_gridPageKey", None)
			oldClass = self._pageClass(oldPageKey[1]) if oldPageKey else ""
			newClass = self._pageClass(pageKey[1]) if pageKey else ""
			self._adoptGrid(grid, pageKey)
			if oldClass != newClass:
				self._rowKey = ""
				self._rowY = None
				self._colX = None
				self._clampState(grid)
			else:
				self._relocate(grid)
			return grid
		newLen = getattr(self, "_lastCaptureLen", 0)
		workLen = getattr(self, "_workLen", 0)
		# 同页贫乏抓取一律丢弃、沿用工作网格（0.1.30 改）：
		# 原先"连丢 4 次就接受贫乏网格"在分析图页是灾难——
		# 图页贫乏态（约 143 字、只剩标题/用户名/底部指数栏
		# 3 行）以秒级反复出现，连丢几次后被当成新网格采用，
		# 行号被夹紧拖走（第 4 行行情行被拖到第 2 行的底部
		# 指数栏行），且当前行签名被污染、后续锚定继续错。
		# 同一页（pageKey 不变）的内容不会真的永久变贫乏，
		# 换页由上面的 pageKey 分支处理，故这里不再设连丢门。
		# 门槛由 0.6 降到 0.5：两种丰富布局（约 738 字与
		# 约 1260 字）互换时 738/1260≈0.59，不该被误丢。
		if newLen >= 0.85 * workLen:
			self._fillHoles(grid, getattr(self, "_workGrid", None))
			self._adoptGrid(grid, pageKey)
			self._relocate(grid)
			return grid
		self._poorStreak = getattr(self, "_poorStreak", 0) + 1
		log.debug(
			"liuTools: 本次抓取贫乏（%d 字，沿用网格 %d 字），丢弃"
			% (newLen, workLen)
		)
		return self._workGrid

	def _fillHoles(self, grid, prev):
		if prev is None or prev is grid:
			return
		scale = self._captureScale(
			[c.y for g in (grid, prev) for row in g.rows for c in row.values()]
		)
		prevByY = []
		for i in range(len(prev.rows)):
			cells = prev.rows[i]
			if cells:
				y = round(sum(c.y for c in cells.values()) / len(cells))
				prevByY.append((y, cells))
		filled = 0
		for i in range(len(grid.rows)):
			cells = grid.rows[i]
			if not cells:
				continue
			y = round(sum(c.y for c in cells.values()) / len(cells))
			match = None
			for py, pcells in prevByY:
				if abs(py - y) <= 6 * scale:
					match = pcells
					break
			if not match:
				continue
			for col, pc in match.items():
				if col in cells:
					continue
				if any(abs(c.x - pc.x) <= 40 * scale for c in cells.values()):
					continue
				cells[col] = pc
				filled += 1
		if filled:
			log.debug("liuTools: 本轮抓取补格 %d 个（沿用上一轮同位置的格）" % filled)

	# ------------------------------------------------------------------
	# 行移动（0.1.28 起去掉滚屏：用户实测滚屏没用且干扰操作——
	# 图页上滚轮会改动图表本身。到边界就停在原地重读当前格，
	# 与既定边界规则一致）
	# ------------------------------------------------------------------
	def _moveRow(self, direction, keepColumn):
		# 指数页中等态网格缺副图指标参数行，区域键靠重试能读、
		# 2/8 整行读不到（1.6.12 真机）：换行前等丰富态
		grid = self._freshGrid()
		if grid is None:
			return
		target = self._row + direction
		if 0 <= target < len(grid.rows):
			self._row = target
			if keepColumn:
				self._col = self._nearestColByX(grid, self._row)
				self._speakCell(grid, self._row, self._col)
			else:
				self._col = self._firstCol(grid, self._row)
				self._speakRowName(grid, self._row)
			return
		self._speakCell(grid, self._row, self._col)

	# ------------------------------------------------------------------
	# 模式内按键脚本
	# ------------------------------------------------------------------
	@script(description="跳到第一行第一列", category=CATEGORY)
	@_guard
	def script_gridFirst(self, gesture):
		grid = self._freshGrid()
		if grid is None:
			return
		self._row = 0
		self._col = self._firstCol(grid, 0)
		self._speakCell(grid, self._row, self._col)

	@script(description="跳到最后一行最后一列", category=CATEGORY)
	@_guard
	def script_gridLast(self, gesture):
		grid = self._freshGrid()
		if grid is None:
			return
		self._row = len(grid.rows) - 1
		self._col = self._lastCol(grid, self._row)
		self._speakCell(grid, self._row, self._col)

	@script(description="上一行", category=CATEGORY)
	@_guard
	def script_gridPrevRow(self, gesture):
		self._moveRow(-1, keepColumn=False)

	@script(description="下一行", category=CATEGORY)
	@_guard
	def script_gridNextRow(self, gesture):
		self._moveRow(1, keepColumn=False)

	@script(description="在当前列内往上移动一格", category=CATEGORY)
	@_guard
	def script_gridColUp(self, gesture):
		self._moveRow(-1, keepColumn=True)

	@script(description="在当前列内往下移动一格", category=CATEGORY)
	@_guard
	def script_gridColDown(self, gesture):
		self._moveRow(1, keepColumn=True)

	def _rowCellsByX(self, grid, row):
		return sorted(grid.rows[row].values(), key=lambda c: c.x)

	def _currentIndexByX(self, grid, row):
		cells = self._rowCellsByX(grid, row)
		if not cells:
			return cells, -1
		if self._colX is None:
			cur = grid.cell(row, self._col)
			for i, c in enumerate(cells):
				if c is cur:
					return cells, i
			return cells, 0
		best = min(range(len(cells)), key=lambda i: abs(cells[i].x - self._colX))
		return cells, best

	def _colOfCell(self, grid, row, cell):
		for c, cl in grid.rows[row].items():
			if cl is cell:
				return c
		return self._col

	def _nearestColByX(self, grid, row):
		cells = grid.rows[row]
		if not cells:
			return self._col
		if self._colX is None:
			return self._col if self._col in cells else self._firstCol(grid, row)
		return min(cells, key=lambda c: abs(cells[c].x - self._colX))

	@script(description="本行前一个元素", category=CATEGORY)
	@_guard
	def script_gridPrevCell(self, gesture):
		grid = self._freshGrid()
		if grid is None:
			return
		cells, i = self._currentIndexByX(grid, self._row)
		log.debug(
			"liuTools: gridPrevCell诊断 本行%d格 当前下标=%d 当前格=%r 左邻=%r"
			% (
				len(cells),
				i,
				cells[i].text if 0 <= i < len(cells) else None,
				cells[i - 1].text if i > 0 else None,
			)
		)
		if cells and i > 0:
			self._col = self._colOfCell(grid, self._row, cells[i - 1])
			self._speakCell(grid, self._row, self._col, withTitle=True)
			return
		if self._row > 0:
			self._row -= 1
			self._col = self._lastCol(grid, self._row)
			self._speakCell(grid, self._row, self._col, withTitle=True)
			return
		self._speakCell(grid, self._row, self._col, withTitle=True)

	@script(description="本行后一个元素", category=CATEGORY)
	@_guard
	def script_gridNextCell(self, gesture):
		grid = self._freshGrid()
		if grid is None:
			return
		cells, i = self._currentIndexByX(grid, self._row)
		log.debug(
			"liuTools: gridNextCell诊断 本行%d格 当前下标=%d 当前格=%r 右邻=%r"
			% (
				len(cells),
				i,
				cells[i].text if 0 <= i < len(cells) else None,
				cells[i + 1].text if 0 <= i < len(cells) - 1 else None,
			)
		)
		if cells and 0 <= i < len(cells) - 1:
			self._col = self._colOfCell(grid, self._row, cells[i + 1])
			self._speakCell(grid, self._row, self._col, withTitle=True)
			return
		if self._row < len(grid.rows) - 1:
			self._row += 1
			self._col = self._firstCol(grid, self._row)
			self._speakRowName(grid, self._row)
			return
		# 已在最后一行：停在原地重读当前格（0.1.28 起不再滚屏）
		self._speakCell(grid, self._row, self._col, withTitle=True)

	@script(description="朗读当前元素", category=CATEGORY)
	@_guard
	def script_gridReadCell(self, gesture):
		grid = self._freshGrid()
		if grid is None:
			return
		self._speakCell(grid, self._row, self._col)

	@script(description="切换整行朗读（2/8换行读整行或只读行名）", category=CATEGORY)
	@_guard
	def script_gridToggleWholeRow(self, gesture):
		self._readWholeRow = not getattr(self, "_readWholeRow", True)
		try:
			config.conf["liuTools"]["readWholeRow"] = self._readWholeRow
		except Exception:
			pass
		ui.message("整行朗读开" if self._readWholeRow else "整行朗读关")

	def _actionBeep(self):
		"""小键盘按键提示音，受音效开关（NVDA+W）控制。"""
		if getattr(self, "_keySound", True):
			_beep(ACTION_BEEP_HZ, ACTION_BEEP_MS)

	@script(
		description="切换小键盘按键音效（长按音效不受影响）",
		category=CATEGORY,
		gestures=["kb:NVDA+w"],
	)
	def script_toggleKeySound(self, gesture):
		self._keySound = not getattr(self, "_keySound", True)
		try:
			config.conf["liuTools"]["keySound"] = self._keySound
		except Exception:
			pass
		log.info("liuTools: 小键盘音效%s" % ("开" if self._keySound else "关"))
		ui.message("音效开" if self._keySound else "音效关")

	@script(description="单击当前元素", category=CATEGORY)
	@_guard
	def script_gridClick(self, gesture):
		self._clickCurrent(right=False)

	@script(description="右击当前元素", category=CATEGORY)
	@_guard
	def script_gridRightClick(self, gesture):
		self._clickCurrent(right=True)

	def _clickCurrent(self, right):
		grid = self._freshGrid()
		if grid is None:
			return
		cell = grid.cell(self._row, self._col)
		if cell is None:
			return
		log.info(
			"liuTools: %s[%d,%d]=%r @(%d,%d)"
			% ("右击" if right else "单击", self._row, self._col, cell.text, cell.x, cell.y)
		)
		_user32.SetCursorPos(cell.x, cell.y)
		time.sleep(0.02)
		if right:
			_user32.mouse_event(_MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
			time.sleep(0.02)
			_user32.mouse_event(_MOUSEEVENTF_RIGHTUP, 0, 0, 0, 0)
		else:
			_user32.mouse_event(_MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
			time.sleep(0.02)
			_user32.mouse_event(_MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)

	# ------------------------------------------------------------------
	# 监视朗读
	# ------------------------------------------------------------------
	def _findWatch(self, name, x):
		"""按行名＋列横坐标找监视着这个格的槽位号，没有返回 None。"""
		tol = 80 * getattr(self, "_capScale", 1.0)
		for slot in sorted(self._watch):
			w = self._watch[slot]
			if w["name"] == name and abs(w["x"] - x) <= tol:
				return slot
		return None

	def _clearWatch(self, announce):
		had = len(self._watch)
		self._watch = {}
		if self._watchLater is not None:
			try:
				self._watchLater.Stop()
			except Exception:
				pass
			self._watchLater = None
		if announce and had:
			_cancelSpeechSafe()
			ui.message("全部监视已停止")

	def _ensureWatchLoop(self):
		if self._watch and self._watchLater is None:
			self._watchLater = wx.CallLater(WATCH_INTERVAL_MS, self._watchPoll)

	def _watchPoll(self):
		self._watchLater = None
		try:
			self._watchPollInner()
		except Exception:
			log.error("liuTools: 监视轮询出错", exc_info=True)
		self._ensureWatchLoop()

	def _watchPollInner(self):
		if not self._watch or not self._mode:
			return
		curPage = self._pageKey()
		active = [
			(slot, self._watch[slot])
			for slot in sorted(self._watch)
			if self._watch[slot]["page"] == curPage
		]
		if not active:
			return
		grid = self._captureGridSafe()
		if grid is None:
			return
		changes = []
		for slot, w in active:
			rowIdx = None
			for i in range(len(grid.rows)):
				if grid.rowName(i) == w["name"]:
					rowIdx = i
					break
			if rowIdx is None and w.get("byIndex"):
				ri = w.get("row")
				if ri is not None and 0 <= ri < len(grid.rows):
					rowIdx = ri
			if rowIdx is None:
				w["miss"] = w.get("miss", 0) + 1
				if w["miss"] >= 3:
					self._watch.pop(slot, None)
					log.info("liuTools: 监视点 %s 连续找不到，取消" % w["name"])
					ui.message("%s 已不在当前页，取消监视" % w["name"])
					if not self._watch:
						self._clearWatch(announce=False)
				continue
			w["miss"] = 0
			cells = grid.rows[rowIdx]
			if not cells:
				continue
			cell = self._watchCell(grid, cells, w)
			if cell is None:
				continue
			if cell.text != w["last"]:
				log.info(
					"liuTools: 监视变化 %s %r -> %r。本轮抓取 %s"
					% (
						w["name"],
						w["last"],
						cell.text,
						getattr(self, "_lastStats", ""),
					)
				)
				changes.append((w["name"], cell.text))
				w["last"] = cell.text
		if not changes:
			return
		if len(self._watch) == 1:
			ui.message(changes[0][1])
			return
		if _SpeechBreak is not None:
			try:
				seq = []
				for name, text in changes:
					if seq:
						seq.append(_SpeechBreak(150))
					seq.append("%s %s" % (name, text))
				speech.speak(seq)
				return
			except Exception:
				log.error("liuTools: 排队朗读失败，改用合并播报", exc_info=True)
		ui.message("；".join("%s %s" % (n, t) for n, t in changes))

	def _rowLabel(self, grid, rowIdx, cell):
		if not (0 <= rowIdx < len(grid.rows)):
			return None
		left = [c for c in grid.rows[rowIdx].values() if c.x < cell.x]
		left.sort(key=lambda c: -c.x)
		for c in left:
			if not _looksNumeric(c.text):
				return c.text
		return None

	def _watchCell(self, grid, cells, w):
		scale = self._captureScale(
			[c.y for row in grid.rows for c in row.values()]
		)
		col = min(cells, key=lambda c: abs(cells[c].x - w["x"]))
		cell = cells[col]
		if abs(cell.x - w["x"]) > 80 * scale:
			return None
		return cell

	@staticmethod
	def _watchSlotFromGesture(gesture):
		"""从监视键手势取槽位号：Shift+Win+小键盘1..9 -> 1..9。"""
		vk = getattr(gesture, "vkCode", None)
		if vk is not None and 0x61 <= vk <= 0x69:
			return vk - 0x60
		name = getattr(gesture, "mainKeyName", "") or ""
		if name.startswith("numpad") and name[6:].isdigit():
			return int(name[6:])
		return 1

	@script(
		description="监视槽位：把当前格挂入本槽监视（槽内已有别的格则覆盖，"
		"正是当前格则停止）",
		category=CATEGORY,
	)
	@_guard
	def script_toggleWatch(self, gesture):
		# 通达信辅助 1.0 起槽键即按即执行（长按停全部已移到监视
		# 综述键）：同一键按住期间的键盘连发（与上次触发间隔
		# ≤0.35 秒）忽略、防连环切换；换键或间隔超过 0.35 秒
		# 视为新的一次按键，立即执行。
		now = time.time()
		slot = self._watchSlotFromGesture(gesture)
		if slot == self._dotSlot and now - self._dotLastInvoke <= 0.35:
			self._dotLastInvoke = now
			return
		self._dotSlot = slot
		self._dotLastInvoke = now
		self._toggleWatchSlot(slot)

	@script(
		description="监视综述：朗读当前各槽位正在监视的点；长按停止全部监视",
		category=CATEGORY,
	)
	@_guard
	def script_watchOverview(self, gesture):
		now = time.time()
		if self._ovLatched:
			self._ovLastInvoke = now
			self._armOvUnlatch()
			return
		if not self._ovPressStart or now - self._ovLastInvoke > 0.35:
			# 新一轮按键：本轮单击尚未执行、长按重新计时
			self._ovPressStart = now
			self._ovClickDone = False
		self._ovLastInvoke = now
		# 持续按住达到长按阈值：停全部监视（蜂鸣确认，松开后补播报）
		if (now - self._ovPressStart) >= LONG_PRESS_MS / 1000.0:
			if self._ovPending is not None:
				try:
					self._ovPending.Stop()
				except Exception:
					pass
				self._ovPending = None
			self._ovPressStart = 0.0
			self._ovLatched = True
			self._armOvUnlatch()
			if self._watch:
				log.info(
					"liuTools: 长按监视综述键达 %d 毫秒，停止全部监视"
					"（蜂鸣确认，松开后补播报）" % LONG_PRESS_MS
				)
				self._clearWatch(announce=False)
				_beep(1200, 150)
				self._stopAnnouncePending = True
			return
		if self._ovClickDone:
			return
		self._ovClickDone = True
		self._ovPending = wx.CallLater(120, self._executeWatchOverview)

	def _armOvUnlatch(self):
		if self._ovHoldLater is not None:
			try:
				self._ovHoldLater.Stop()
			except Exception:
				pass
		self._ovHoldLater = wx.CallLater(600, self._unlatchOv)

	def _unlatchOv(self):
		self._ovHoldLater = None
		self._ovLatched = False
		if self._stopAnnouncePending:
			self._stopAnnouncePending = False
			if self._mode:
				log.info("liuTools: 播报全部监视已停止（松开后补播报）")
				ui.message("全部监视已停止")

	def _executeWatchOverview(self):
		self._ovPending = None
		if not self._mode:
			return
		self._actionBeep()
		if not self._watch:
			_cancelSpeechSafe()
			ui.message("目前没有监视点")
			return
		parts = [
			"%d号槽，%s，%s"
			% (slot, self._watch[slot]["name"], self._watch[slot]["last"])
			for slot in sorted(self._watch)
		]
		log.info(
			"liuTools: 监视综述 共 %d 个：%s" % (len(parts), "；".join(parts))
		)
		_cancelSpeechSafe()
		ui.message("共 %d 个监视点。%s" % (len(parts), "；".join(parts)))

	def _toggleWatchSlot(self, slot):
		"""槽位键单击（1.1 槽位制，用户定案）：

		- 当前格已被别的槽监视：只播报所在槽，不重复挂；
		- 当前格正是本槽监视的格：停止本槽；
		- 其余情况：把当前格挂入本槽（本槽已有别的格则覆盖）。
		"""
		if not self._mode:
			return
		self._actionBeep()
		grid = self._freshGrid()
		if grid is None:
			return
		cell = grid.cell(self._row, self._col)
		if cell is None:
			return
		name = grid.rowName(self._row) or cell.text
		byIndex = False
		if _looksNumeric(name):
			label = self._rowLabel(grid, self._row, cell)
			if label:
				name = label
			byIndex = True
		watchedBy = self._findWatch(name, cell.x)
		if watchedBy is not None and watchedBy != slot:
			log.info(
				"liuTools: %s 已在 %d 号槽监视，不重复挂" % (name, watchedBy)
			)
			ui.message("已在 %d 号槽监视" % watchedBy)
			return
		if watchedBy == slot:
			del self._watch[slot]
			log.info("liuTools: 停止监视 %d 号槽 %s" % (slot, name))
			ui.message("停止监视 %d，%s" % (slot, name))
			if not self._watch:
				self._clearWatch(announce=False)
			return
		had = slot in self._watch
		self._watch[slot] = {
			"name": name,
			"col": self._col,
			"x": cell.x,
			"last": cell.text,
			"page": self._pageKey(),
			"miss": 0,
			"row": self._row,
			"byIndex": byIndex,
		}
		if had:
			log.info(
				"liuTools: 覆盖监视 %d 号槽 %s %r" % (slot, name, cell.text)
			)
		else:
			log.info(
				"liuTools: 添加监视 %d 号槽 %s %r" % (slot, name, cell.text)
			)
		ui.message("监视 %d，%s，%s" % (slot, name, cell.text))
		self._ensureWatchLoop()