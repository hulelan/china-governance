"""
Press-release / press-conference sections of sub-national sites (2026-11-30).

"We crawl the province" is not "we crawl its press hall": a provincial or city
portal's 新闻发布会 / 新闻发布 / 权威发布 column is usually not among the sections its
crawler was built for (gkmlpt reads the Guangdong 政府信息公开 API, the dept group reads
policy columns). This module is a REGISTRY of those press columns, audited site by site
in docs/working/press-sections-all-sites.md (machine pass:
scripts/rnd/discovery/press_section_audit.py; each entry below passed
scripts/rnd/discovery/probe_section.py from the droplet: rows listed, bodies extracted).

Each entry crawls INTO AN EXISTING site_key (`site_key` below), so a press transcript
from 广东省人民政府 lands under `gd` beside its policy documents, and
`build_section_registry.collect` (which honours a registry cfg's `site_key`) shows the
column as one more declared section of that site. The site row belongs to the site's
own crawler: this module creates it only when absent and never rewrites it (gkmlpt
keeps its `sid` there; store_site's upsert would clobber it, see sz_gazette._ensure_site).

Listing, bodies and dates are govcms's (`_pages`, `_list_articles`, `_extract_body`,
`_meta_date`), behind govcms's zone breaker, so a dead zone costs one breaker trip, not
a timeout per section. `press_tier` orders the entries the way the audit does
(1 province portal, 2 big city, 3 provincial department, 4 other city, 5 district or
bureau); it is deliberately NOT called `tier`, because the registry reads a site's
`tier` for scheduling and these sites belong to other crawlers.

Usage:
    python3 -m crawlers.press --list-sites
    python3 -m crawlers.press --site gd_xwfbh --list-only        # one entry, metadata only
    python3 -m crawlers.press --tier 1,2 --db X.db               # what the nightly runs (page 0)
    python3 -m crawlers.press --tier 1 --deep --max-pages 10 --limit 300 --db X.db   # backfill
"""
import argparse
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import nullcontext
import html as H
from urllib.parse import urljoin, urlparse

from crawlers import govcms
from crawlers.base import (
    REQUEST_DELAY, init_db, log, next_id, save_raw_html, store_document, store_site,
)
from crawlers.gov import _extract_metadata_table

UA = govcms.UA
# Read by build_section_registry.collect: these entries add sections to sites other
# crawlers own; they never make `press` the site's module or schedule.
BORROWS_SITES = True

# entry key -> {site_key, name, base_url, admin_level, press_tier, sections, label,
#               optional include (URL regex), exclude_title (title regex)}
# `sections` are absolute list URLs (a press hall often sits on its own subdomain).
# `label` is the column's own name, kept for the audit table. Every entry carries the
# probe result it was added on: listed rows / body median chars / held before.
PRESS_SITES: dict = {
    "bj_xwfbh": {"site_key": "bj", "name": 'Beijing Municipality', "base_url": "https://www.beijing.gov.cn",
        "admin_level": "provincial", "press_tier": 1, "label": "市政府新闻发布会",
        "sections": ["https://www.beijing.gov.cn/shipin/szfxwfbh/"], "link_re": r"/shipin/Interviewlive/\d+\.html$", "body_re": r'id="interviewTextList"',
        "note": "probe 2026-11-30: 9 rows (page 0 only; pager /szfxwfbh/page/<n> not walked), bodies 11388-12959"},
    "sh_xwfbh": {"site_key": "sh", "name": 'Shanghai Municipality', "base_url": "https://www.shanghai.gov.cn",
        "admin_level": "provincial", "press_tier": 1, "label": "市政府新闻发布会",
        "sections": ["https://www.shanghai.gov.cn/nw9819/index.html"], "include": r"/nw9822/", "exclude_title": r"^焦点关注$",
        "note": "probe 2026-11-30: 9 conference rows after include, held 0, bodies 1937-2652"},
    "js_xwfbh": {"site_key": "js", "name": 'Jiangsu Province', "base_url": "https://www.jiangsu.gov.cn",
        "admin_level": "provincial", "press_tier": 1, "label": "新闻发布会",
        "sections": ["https://www.jiangsu.gov.cn/col/col47209/index.html"], "include": r"/art_46548_",
        "note": "probe 2026-11-30: 11 rows, held 0, bodies 2691;9161"},
    "hunan_xwfbh": {"site_key": "hunan", "name": 'Hunan Province (湖南省)', "base_url": "http://www.hunan.gov.cn",
        "admin_level": "provincial", "press_tier": 1, "label": "新闻发布会",
        "sections": ["http://www.hunan.gov.cn/hnszf/hdjl/xwfbhhd/xwfbh.html"],
        "note": "probe 2026-11-30: 5 rows, held 0, bodies 2577;2853"},
    "liaoning_xwfbh": {"site_key": "liaoning", "name": 'Liaoning Province (辽宁省)', "base_url": "https://www.ln.gov.cn",
        "admin_level": "provincial", "press_tier": 1, "label": "新闻发布会 (2026)",
        "sections": ["https://www.ln.gov.cn/web/spzb/2026nxwfbh/index.shtml"],
        "note": "probe 2026-11-30: 17 rows, held 1, bodies 6699;5590"},
    "xinjiang_xwfb": {"site_key": "xinjiang", "name": 'Xinjiang (新疆维吾尔自治区)', "base_url": "https://www.xinjiang.gov.cn",
        "admin_level": "provincial", "press_tier": 1, "label": "新闻发布",
        "sections": ["https://www.xinjiang.gov.cn/xinjiang/xwfb/zwgk_com_list.shtml"],
        "note": "probe 2026-11-30: 11 rows, all already held via govcms /xinjiang/zwgk/zw.shtml, bodies 6545-9073"},
    "gz_xwfbh": {"site_key": "gz", "name": 'Guangzhou', "base_url": "http://www.gz.gov.cn",
        "admin_level": "municipal", "press_tier": 2, "label": "新闻发布会",
        "sections": ["https://www.gz.gov.cn/zt/gzsrmzfxwfbh/index.html"], "page_start": 2,
        "note": "probe 2026-11-30: 20 rows, held 0, bodies 1693;5122"},
    "sz_xwtg": {"site_key": "sz", "name": 'Shenzhen Main Portal', "base_url": "http://www.sz.gov.cn",
        "admin_level": "municipal", "press_tier": 2, "label": "新闻发言人 新闻发布稿",
        "sections": ["https://www.sz.gov.cn/cn/xxgk/xwfyr/xwtg/index.html"], "page_start": 2,
        "note": "probe 2026-11-30: 10 rows, held 0, bodies 5835;9659"},
    "suzhou_xwfbh": {"site_key": "suzhou", "name": 'Suzhou Municipality', "base_url": "http://www.suzhou.gov.cn",
        "admin_level": "municipal", "press_tier": 2, "label": "新闻发布会",
        "sections": ["http://www.suzhou.gov.cn/szsrmzf/xwfbh/xwfbh.shtml"],
        "note": "probe 2026-11-30: 11 rows, held 4, bodies 1003;992"},
    "jiangmen_xwfbh": {"site_key": "jiangmen", "name": 'Jiangmen', "base_url": "http://www.jiangmen.gov.cn",
        "admin_level": "municipal", "press_tier": 2, "label": "新闻发布会",
        "sections": ["http://www.jiangmen.gov.cn/newzwgk/hygq/xwfbh/index.html"], "page_start": 2,
        "note": "probe 2026-11-30: 21 rows, held 0, bodies 770;2083"},
    "heyuan_xwfbh": {"site_key": "heyuan", "name": 'Heyuan', "base_url": "http://www.heyuan.gov.cn",
        "admin_level": "municipal", "press_tier": 2, "label": "新闻发布会",
        "sections": ["http://www.heyuan.gov.cn/zwgk/jdhy/xwfbh/index.html"], "page_start": 2,
        "note": "probe 2026-11-30: 12 rows, held 0, bodies 16200;13932"},
    "jieyang_xwfbh": {"site_key": "jieyang", "name": 'Jieyang', "base_url": "http://www.jieyang.gov.cn",
        "admin_level": "municipal", "press_tier": 2, "label": "新闻发布会",
        "sections": ["http://www.jieyang.gov.cn/zwgk/jdhy/xwfbh/index.html"], "page_start": 2,
        "note": "probe 2026-11-30: 16 rows, held 0, bodies 1815;520"},
    "shantou_xwfbh": {"site_key": "shantou", "name": 'Shantou', "base_url": "http://www.shantou.gov.cn",
        "admin_level": "municipal", "press_tier": 2, "label": "新闻发布会",
        "sections": ["https://www.shantou.gov.cn/cnst/jdhy/hygq/xwfbh/index.html"], "page_start": 2,
        "note": "probe 2026-11-30: 20 rows, held 0, bodies 2672;1061"},
    "shanwei_xwfb": {"site_key": "shanwei", "name": 'Shanwei', "base_url": "http://www.shanwei.gov.cn",
        "admin_level": "municipal", "press_tier": 2, "label": "新闻发布会",
        "sections": ["http://www.shanwei.gov.cn/shanwei/zmhd/hygq/xwfb/index.html"], "page_start": 2,
        "note": "probe 2026-11-30: 21 rows, held 0, bodies 619;764"},
    "zhanjiang_xwfbh": {"site_key": "zhanjiang", "name": 'Zhanjiang', "base_url": "http://www.zhanjiang.gov.cn",
        "admin_level": "municipal", "press_tier": 2, "label": "新闻发布会",
        "sections": ["https://www.zhanjiang.gov.cn/zfxwfbh/index.html"], "page_start": 2,
        "note": "probe 2026-11-30: 25 rows, held 10, bodies 1571;836"},
    "fj_fgw_xwfbh": {"site_key": "fj_fgw", "name": '福建省发展和改革委员会', "base_url": "https://fgw.fujian.gov.cn",
        "admin_level": "provincial", "press_tier": 3, "label": "新闻发布会",
        "sections": ["https://fgw.fujian.gov.cn/jdhy/xwfbh/"],
        "note": "probe 2026-11-30: 96 rows, held 8, bodies 1967;1967"},
    "fj_sthjt_xwfbh": {"site_key": "fj_sthjt", "name": '福建省生态环境厅', "base_url": "https://sthjt.fujian.gov.cn",
        "admin_level": "provincial", "press_tier": 3, "label": "新闻发布会",
        "sections": ["https://sthjt.fujian.gov.cn/zwgk/wjjd/xwfbh/"],
        "note": "probe 2026-11-30: 72 rows, held 0, bodies 1963;12726"},
    "gdct_xwfbh": {"site_key": "gdct", "name": 'Guangdong Culture & Tourism Dept (文旅厅)', "base_url": "https://whly.gd.gov.cn",
        "admin_level": "provincial", "press_tier": 3, "label": "新闻发布会",
        "sections": ["https://whly.gd.gov.cn/open_newxwfbh/index.html"], "page_start": 2,
        "note": "probe 2026-11-30: 22 rows, held 0, bodies 1438;288"},
    "gdwjw_xwfbh": {"site_key": "gdwjw", "name": 'Guangdong Health Commission (卫健委)', "base_url": "https://wsjkw.gd.gov.cn",
        "admin_level": "provincial", "press_tier": 3, "label": "新闻发布会",
        "sections": ["https://wsjkw.gd.gov.cn/zwyw_xwfbh/index.html"], "page_start": 2,
        "note": "probe 2026-11-30: 5 rows, held 0, bodies 10309;9215"},
    "hn_zrzyt_ftsl": {"site_key": "hn_zrzyt", "name": 'Hunan Natural Resources Dept (湖南自然资源厅)', "base_url": "http://zrzyt.hunan.gov.cn",
        "admin_level": "provincial", "press_tier": 3, "label": "新闻发布会 (访谈实录)",
        "sections": ["http://zrzyt.hunan.gov.cn/zrzyt/hdjl/zxts/ftsl/index.html"],
        "note": "probe 2026-11-30: 6 rows, held 4, bodies 1424;3897"},
    "js_mzt_xwfbh": {"site_key": "js_mzt", "name": 'Jiangsu Civil Affairs Dept (江苏民政厅)', "base_url": "https://mzt.jiangsu.gov.cn",
        "admin_level": "provincial", "press_tier": 3, "label": "新闻发布会",
        "sections": ["https://mzt.jiangsu.gov.cn/col/col87922/index.html"],
        "note": "probe 2026-11-30: 18 rows, held 0, bodies 4213;14576"},
    "js_sthjt_xwfbh": {"site_key": "js_sthjt", "name": 'Jiangsu Ecology & Environment Dept (江苏生态环境厅)', "base_url": "https://sthjt.jiangsu.gov.cn",
        "admin_level": "provincial", "press_tier": 3, "label": "新闻发布会",
        "sections": ["https://sthjt.jiangsu.gov.cn/col/col83836/index.html"],
        "note": "probe 2026-11-30: 29 rows, held 0, bodies 6066;240"},
    "js_kxjst_xwfb": {"site_key": "js_kxjst", "name": 'Jiangsu S&T Dept (江苏科技厅)', "base_url": "https://kxjst.jiangsu.gov.cn",
        "admin_level": "provincial", "press_tier": 3, "label": "新闻发布",
        "sections": ["https://kxjst.jiangsu.gov.cn/col/col83291/index.html"],
        "note": "probe 2026-11-30: 18 rows, held 0, bodies 9189;11172"},
    "js_scjgj_xwfbh": {"site_key": "js_scjgj", "name": 'Jiangsu Market Regulation Bureau (江苏市场监管局)', "base_url": "https://scjgj.jiangsu.gov.cn",
        "admin_level": "provincial", "press_tier": 3, "label": "新闻发布会",
        "sections": ["https://scjgj.jiangsu.gov.cn/col/col78962/index.html"],
        "note": "probe 2026-11-30: 21 rows, held 0, bodies 1192;1577"},
    "jsrd_xwfb": {"site_key": "jsrd", "name": "Jiangsu Provincial People's Congress (江苏省人大)", "base_url": "https://www.jsrd.gov.cn",
        "admin_level": "provincial", "press_tier": 3, "label": "新闻发布",
        "sections": ["https://www.jsrd.gov.cn/xwzx/xwfb/"],
        "note": "probe 2026-11-30: 15 rows, held 0, bodies 3482;4244"},
    "ahsz_xwfbh": {"site_key": "ahsz", "name": '宿州市', "base_url": "https://www.ahsz.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["https://www.ahsz.gov.cn/zwgk/ztzl/xwfbh/xwfbh/index.html"],
        "note": "probe 2026-11-30: 6 rows, held 0, bodies 2726"},
    "bjb_jtw_xwfbh": {"site_key": "bjb_jtw", "name": 'Beijing Transport Commission (北京市交通委)', "base_url": "https://jtw.beijing.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["https://jtw.beijing.gov.cn/xxgk/xwfbh/"],
        "note": "probe 2026-11-30: 30 rows, held 0, bodies 3012;1168"},
    "bynr_xwfbh": {"site_key": "bynr", "name": '巴彦淖尔市', "base_url": "https://www.bynr.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["https://www.bynr.gov.cn/zmhd/xwfbh/"],
        "note": "probe 2026-11-30: 15 rows, held 0, bodies 9548;6790"},
    "hbqj_xwfbh": {"site_key": "hbqj", "name": '潜江市', "base_url": "https://www.hbqj.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["https://www.hbqj.gov.cn/zmhd/xwfbh/"],
        "note": "probe 2026-11-30: 16 rows, held 5, bodies 5145;5170"},
    "huangshi_xwfbh": {"site_key": "huangshi", "name": 'Huangshi (黄石市)', "base_url": "https://www.huangshi.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["https://www.huangshi.gov.cn/jdhy/xwfbh/"],
        "note": "probe 2026-11-30: 10 rows, held 0, bodies 7779;7195"},
    "jcgov_xwfbh": {"site_key": "jcgov", "name": '晋城市', "base_url": "https://www.jcgov.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["https://www.jcgov.gov.cn/zwgk/xwfbh/"],
        "note": "probe 2026-11-30: 25 rows, held 5, bodies 5430;5351"},
    "lasa_xwfbh": {"site_key": "lasa", "name": '拉萨市', "base_url": "https://www.lasa.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["https://www.lasa.gov.cn/lasa/xwfbh/hd_xwfbh.shtml"],
        "note": "probe 2026-11-30: 11 rows, held 0, bodies 7690;5178"},
    "linzhi_xwfbh": {"site_key": "linzhi", "name": '林芝市', "base_url": "http://www.linzhi.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["http://www.linzhi.gov.cn/linzhi/zwgk/xwfbh.shtml"],
        "note": "probe 2026-11-30: 20 rows, held 3, bodies 732;856"},
    "liuzhou_xwfbh": {"site_key": "liuzhou", "name": 'Liuzhou (柳州市)', "base_url": "http://www.liuzhou.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["http://www.liuzhou.gov.cn/hdhy/xwfbh/"],
        "note": "probe 2026-11-30: 19 rows, held 3, bodies 5269;240"},
    "quanzhou_xwfbh": {"site_key": "quanzhou", "name": 'Quanzhou (泉州市)', "base_url": "http://www.quanzhou.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["http://www.quanzhou.gov.cn/zfb/xxgk/ztxxgk/xwfbh/"],
        "note": "probe 2026-11-30: 15 rows, held 0, bodies 5243;2207"},
    "sm_xwfbh": {"site_key": "sm", "name": '三明市', "base_url": "https://www.sm.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["http://www.sm.gov.cn/zcjd/xwfbh/"],
        "note": "probe 2026-11-30: 50 rows, held 4, bodies 971;1250"},
    "tianmen_xwfbh": {"site_key": "tianmen", "name": 'Tianmen (天门市)', "base_url": "https://www.tianmen.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["https://www.tianmen.gov.cn/hdjl/xwfbh/"],
        "note": "probe 2026-11-30: 2 rows, held 0, bodies 6293;7355"},
    "wuxi_xwfbh": {"site_key": "wuxi", "name": '无锡市', "base_url": "https://www.wuxi.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["https://www.wuxi.gov.cn/ztzl/xwfbh/index.shtml"],
        "note": "probe 2026-11-30: 13 rows, held 4, bodies 10147;7051"},
    "xjkz_xwfbh": {"site_key": "xjkz", "name": '克孜勒苏柯尔克孜自治州', "base_url": "https://www.xjkz.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["https://www.xjkz.gov.cn/xjkz/c101711/xxgk_kzzf_gksx.shtml"],
        "note": "probe 2026-11-30: 15 rows, held 7, bodies 2395;1931"},
    "xlgl_xwfbh": {"site_key": "xlgl", "name": '锡林郭勒盟', "base_url": "https://www.xlgl.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["https://www.xlgl.gov.cn/xlgl/zw/zwgk/xwfbh/index.html"],
        "note": "probe 2026-11-30: 10 rows, held 4, bodies 7324;4309"},
    "yinchuan_xwfbh": {"site_key": "yinchuan", "name": 'Yinchuan (银川市)', "base_url": "https://www.yinchuan.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["https://www.yinchuan.gov.cn/xxgk/zfxxgkml/xwfbh/"],
        "note": "probe 2026-11-30: 16 rows, held 3, bodies 2423;2361"},
    "xjyl_xwfbh": {"site_key": "xjyl", "name": '伊犁哈萨克自治州', "base_url": "https://www.xjyl.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "政府新闻发布会",
        "sections": ["https://www.xjyl.gov.cn/xjylz/c112791/xxgk_list.shtml"],
        "note": "probe 2026-11-30: 20 rows, held 0, bodies 5165;5241"},
    "szd_zjg_xwfbh": {"site_key": "szd_zjg", "name": 'Zhangjiagang (苏州张家港市)', "base_url": "https://www.zjg.gov.cn",
        "admin_level": "district", "press_tier": 5, "label": "新闻发布会",
        "sections": ["https://www.zjg.gov.cn/zjg/xwfbh/xwfbh.shtml"],
        "note": "probe 2026-11-30: 16 rows, held 1, bodies 3945;2623"},
    "szd_wujiang_xwfbh": {"site_key": "szd_wujiang", "name": 'Suzhou Wujiang District (苏州吴江区)', "base_url": "https://www.wujiang.gov.cn",
        "admin_level": "district", "press_tier": 5, "label": "新闻发布会",
        "sections": ["https://www.wujiang.gov.cn/zgwj/xwfbh/xwzx_list.shtml"],
        "note": "probe 2026-11-30: 10 rows, held 2, bodies 746;336"},
    "wxd_binhu_xwfbh": {"site_key": "wxd_binhu", "name": 'Wuxi Binhu District (无锡滨湖区)', "base_url": "http://www.wxbh.gov.cn",
        "admin_level": "district", "press_tier": 5, "label": "新闻发布会",
        "sections": ["http://www.wxbh.gov.cn/zfxxgk/xwfbh/xwfbhsp/index.shtml"],
        "note": "probe 2026-11-30: 20 rows, held 0, bodies 1026;611"},
    "wxd_jiangyin_xwfbh": {"site_key": "wxd_jiangyin", "name": 'Jiangyin (无锡江阴市)', "base_url": "https://www.jiangyin.gov.cn",
        "admin_level": "district", "press_tier": 5, "label": "新闻发布会",
        "sections": ["http://www.jiangyin.gov.cn/zt/xwfbhsy/index.shtml"],
        "note": "probe 2026-11-30: 10 rows, held 3, bodies 1171;234"},
    "wxd_yixing_xwfbh": {"site_key": "wxd_yixing", "name": 'Yixing (无锡宜兴市)', "base_url": "https://www.yixing.gov.cn",
        "admin_level": "district", "press_tier": 5, "label": "市政府新闻发布会",
        "sections": ["http://www.yixing.gov.cn/zgyx/zzxx/ztzl/dqzt/xwfbh/index.shtml"],
        "note": "probe 2026-11-30: 6 rows, held 0, bodies 2845;2631"},
    "gdii_zxft": {"site_key": "gdii", "name": 'Guangdong Industry & IT Dept (工信厅)', "base_url": "https://gdii.gd.gov.cn",
        "admin_level": "provincial", "press_tier": 3, "label": "在线访谈 (新闻发布会)",
        "sections": ["https://gdii.gd.gov.cn/zxft3285/index.html"],
        "note": "probe 2026-11-30: 12 rows, held 0, bodies 1517;766"},
    "gdstats_jjxsfbh": {"site_key": "gdstats", "name": 'Guangdong Statistics Bureau (统计局)', "base_url": "https://stats.gd.gov.cn",
        "admin_level": "provincial", "press_tier": 3, "label": "经济形势新闻发布会",
        "sections": ["http://stats.gd.gov.cn/jjxsxwfbh/index.html"],
        "note": "probe 2026-11-30: 20 rows, held 0, bodies 3541;3236"},
    "xz_sft_xwfbh": {"site_key": "xz_sft", "name": 'Tibet Justice Dept (西藏司法厅)', "base_url": "https://sft.xizang.gov.cn",
        "admin_level": "provincial", "press_tier": 3, "label": "新闻发布会",
        "sections": ["https://sft.xizang.gov.cn/xwzx/xwfbh/"],
        "note": "probe 2026-11-30: 28 rows, held 8, bodies 2607;673"},
    "xz_ylbzj_xwfbh": {"site_key": "xz_ylbzj", "name": 'Tibet Healthcare Security Bureau (西藏医保局)', "base_url": "https://ylbzj.xizang.gov.cn",
        "admin_level": "provincial", "press_tier": 3, "label": "新闻发布会",
        "sections": ["http://ylbzj.xizang.gov.cn/zwgk/xwfbh/"],
        "note": "probe 2026-11-30: 5 rows, held 0, bodies 741;1287"},
    "huaihua_xwfbh": {"site_key": "huaihua", "name": 'Huaihua (怀化市)', "base_url": "http://www.huaihua.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["http://www.huaihua.gov.cn/huaihua/c100345/list.shtml"],
        "note": "probe 2026-11-30: 15 rows, held 0, bodies 750;650"},
    "taizhou_js_xwfb": {"site_key": "taizhou_js", "name": 'Taizhou (泰州市)', "base_url": "http://www.taizhou.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布",
        "sections": ["http://www.taizhou.gov.cn/dwzw/xwfb/index.html"],
        "note": "probe 2026-11-30: 24 rows, held 2, bodies 1218;859"},
    "tongliao_xwfbh": {"site_key": "tongliao", "name": 'Tongliao (通辽市)', "base_url": "https://www.tongliao.gov.cn",
        "admin_level": "municipal", "press_tier": 4, "label": "新闻发布会",
        "sections": ["https://www.tongliao.gov.cn/xwzx/xwfbh/"],
        "note": "probe 2026-11-30: 17 rows, held 2, bodies 704;578"},
    "wxd_xinwu_xwfbh": {"site_key": "wxd_xinwu", "name": 'Wuxi Xinwu District / High-tech Zone (无锡新吴区)', "base_url": "http://www.wnd.gov.cn",
        "admin_level": "district", "press_tier": 5, "label": "新闻发布会",
        "sections": ["http://www.wnd.gov.cn/xwzx/xwfbh/index.shtml"],
        "note": "probe 2026-11-30: 18 rows, held 0, bodies 1060;1834"},
}


def entries(tiers=None, keys=None) -> list:
    """Registry keys selected by press_tier and/or entry-or-site key. Pure."""
    out = []
    for k, cfg in PRESS_SITES.items():
        if tiers and str(cfg.get("press_tier")) not in tiers:
            continue
        if keys and k not in keys and cfg["site_key"] not in keys:
            continue
        out.append(k)
    return out


def _ensure_site(conn, cfg: dict) -> None:
    """Create the site row only when absent: never rewrite another crawler's row."""
    if not conn.execute("SELECT 1 FROM sites WHERE site_key=?", (cfg["site_key"],)).fetchone():
        store_site(conn, cfg["site_key"], {"name": cfg["name"], "base_url": cfg["base_url"],
                                           "admin_level": cfg["admin_level"]})
        conn.commit()


_A_RE = re.compile(r'<a\b[^>]*?href\s*=\s*["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', re.S | re.I)
_DATE_RE = re.compile(r"(\d{4})[-/年.](\d{1,2})[-/月.](\d{1,2})")


def link_rows(html: str, page_url: str, href_re: str) -> list:
    """Rows of a press list whose article URLs are in NO govcms dialect (北京 视频北京
    /shipin/Interviewlive/<n>.html): every same-host anchor whose href matches the
    entry's `link_re`, title from the anchor's title attribute or text, date from the
    text right after the anchor (the row's own date; '' if none, and the body date
    fills it). Pure: pinned by tests/test_press_crawler.py."""
    host = urlparse(page_url).netloc
    out, seen = [], {}
    for m in _A_RE.finditer(html):
        href = H.unescape(m.group(1).strip())
        if not re.search(href_re, href):
            continue
        url = urljoin(page_url, href)
        if urlparse(url).netloc != host:
            continue
        ta = re.search(r'title\s*=\s*["\']([^"\']+)', m.group(0))
        title = govcms._clean(ta.group(1) if ta else m.group(2))
        dm = _DATE_RE.search(re.sub(r"<[^>]+>", " ", html[m.end():m.end() + 160]))
        date = f"{dm.group(1)}-{int(dm.group(2)):02d}-{int(dm.group(3)):02d}" if dm else ""
        if url in seen:                       # an image link then a title link: keep the titled one
            if title and not out[seen[url]]["title"]:
                out[seen[url]]["title"] = title
            continue
        seen[url] = len(out)
        out.append({"url": url, "title": title, "date": date})
    return [r for r in out if r["title"]]


_SCRIPT_BLOCK = re.compile(r"<script\b[^>]*>(.*?)</script>", re.S | re.I)
_JS_URL = re.compile(r'\burl\s*=\s*"([^"]+)"')
_JS_TITLE = re.compile(r'\btitle\s*=\s*"([^"]+)"')
_TDATE = re.compile(r"/t(\d{4})(\d{2})(\d{2})_\d+\.s?html?$")


def script_rows(html: str, page_url: str) -> list:
    """Rows that a TRS list writes with document.writeln (武汉 /zwgk/xwfbh/): each <li>
    holds a <script> assigning `url = "./202611/t…shtml"` and `var title = "…"`, so the
    HTML has no anchor at all. The LAST non-empty url wins (the template first tries a
    redirect field, then falls back to the article path). Pure."""
    host = urlparse(page_url).netloc
    out, seen = [], set()
    for blk in _SCRIPT_BLOCK.findall(html):
        if "writeln" not in blk:
            continue
        urls = [u for u in _JS_URL.findall(blk) if u.strip()]
        titles = [t for t in _JS_TITLE.findall(blk) if t.strip()]
        if not urls or not titles:
            continue
        url = urljoin(page_url, H.unescape(urls[-1].strip()))
        if urlparse(url).netloc != host or url in seen:
            continue
        seen.add(url)
        dm = _TDATE.search(url)
        out.append({"url": url, "title": govcms._clean(titles[0]),
                    "date": f"{dm.group(1)}-{dm.group(2)}-{dm.group(3)}" if dm else ""})
    return out


# A row whose anchor text is a button, not a title (江苏 lists each conference's
# transcript as "图文实录>>"); the page's own title is used instead.
_GENERIC_TITLE = re.compile(r"^(图文实录|文字实录|实录|详情|查看|更多|全文|视频|直播)")
_META_TITLE = re.compile(r'<meta\s+name="ArticleTitle"\s+content="([^"]+)"', re.I)
_HTML_TITLE = re.compile(r"<title>(.*?)</title>", re.S | re.I)


def page_title(html: str) -> str:
    m = _META_TITLE.search(html or "")
    if m:
        return govcms._clean(m.group(1))
    m = _HTML_TITLE.search(html or "")
    if not m:
        return ""
    t = govcms._clean(m.group(1))
    return re.split(r"\s*[_|｜]\s*|\s+-\s+", t)[0].strip()


def body_of(html: str, cfg: dict = None) -> str:
    """Article text: the entry's `body_re` container first (北京's transcript sits in
    <ul id="interviewTextList"> under a 文字实录 tab, which the generic extractor misses
    because the page's first content box is the 162-char header), then govcms's."""
    cfg = cfg or {}
    if cfg.get("body_re"):
        m = re.search(cfg["body_re"], html)
        if m:
            t = govcms._region_text(govcms._container_region(html, m.start()))
            if len(t) > 80:
                return t
    return govcms._extract_body(html)


# Footer links listed in the same dialect as the rows (广东 /yw/content/post_100915.html =
# 关于本网, 湖南自然资源厅 版权声明 / 使用帮助 / 隐私保护, 武汉 隐私声明): never an article.
_CHROME_TITLE = re.compile(r"^\s*(版权声明|使用帮助|隐私保护|隐私声明|隐私政策|网站地图|关于本网|"
                           r"网站声明|关于我们|联系我们|免责声明|网站纠错|无障碍)\s*$")


def list_rows(html: str, page_url: str, deep: bool = False, cfg: dict = None) -> list:
    """One list page -> [{url,title,date}]: govcms's lister, then its datasource fallback,
    then the entry's own filters. A press-hall page also links its sidebar, footer and
    spokesperson bios in the same dialect as its rows (上海 nw9824 = 发言人简介, 广东's
    footer = 关于本网), so an entry may keep only `include` URLs and drop `exclude` titles."""
    cfg = cfg or {}
    if cfg.get("link_re"):
        rows = link_rows(html, page_url, cfg["link_re"])
    elif cfg.get("script_rows"):
        rows = script_rows(html, page_url)
    else:
        rows = govcms._list_articles(html, page_url)
        if not rows:
            rows = govcms._datasource_rows(html, page_url, deep)
    rows = [r for r in rows if not _CHROME_TITLE.match(r["title"])]
    if cfg.get("include"):
        rows = [r for r in rows if re.search(cfg["include"], r["url"])]
    if cfg.get("exclude_title"):
        rows = [r for r in rows if not re.search(cfg["exclude_title"], r["title"])]
    return rows


def crawl_entry(conn, key: str, fetch_bodies=True, deep=False, max_pages=30,
                limit=0, write_lock=None) -> int:
    cfg = PRESS_SITES[key]
    site_key = cfg["site_key"]
    wlock = write_lock if write_lock is not None else nullcontext()
    with wlock:
        _ensure_site(conn, cfg)
    stored = 0
    for section in cfg["sections"]:
        if govcms.zone_tripped(section):
            log.warning(f"[{key}] {section}: zone {govcms.zone_of(section)} tripped, skipped")
            continue
        for page_url, html in govcms._pages(section, section, deep, max_pages, cfg):
            rows = list_rows(html, page_url, deep, cfg)
            new = 0
            for it in rows:
                if limit and stored >= limit:
                    break
                alt = (it["url"].replace("https://", "http://", 1) if it["url"].startswith("https://")
                       else it["url"].replace("http://", "https://", 1))
                if conn.execute("SELECT 1 FROM documents WHERE url != '' AND url IN (?, ?)",
                                (it["url"], alt)).fetchone():
                    continue
                new += 1
                body, dh, meta = "", None, {}
                if fetch_bodies:
                    try:
                        dh = govcms._zfetch(it["url"], headers=UA)
                        body = body_of(dh, cfg)
                        meta = _extract_metadata_table(dh)
                        it["date"] = govcms._meta_date(dh) or it["date"] or govcms._body_date(dh)
                        if _GENERIC_TITLE.match(it["title"]):
                            it["title"] = page_title(dh) or it["title"]
                    except Exception as e:
                        log.warning(f"    body {it['url']}: {e}")
                    time.sleep(REQUEST_DELAY)
                with wlock:
                    doc_id = next_id(conn)
                    raw = save_raw_html(site_key, doc_id, dh) if dh is not None else ""
                    store_document(conn, site_key, {
                        "id": doc_id, "title": meta.get("title") or it["title"],
                        "document_number": meta.get("document_number", ""),
                        "publisher": meta.get("publisher", ""),
                        "date_published": it["date"],
                        "body_text_cn": body, "url": it["url"],
                        "classify_main_name": section, "raw_html_path": raw,
                        "admin_level": cfg["admin_level"],
                    })
                    conn.commit()
                    stored += 1
            log.info(f"  [{key}] {page_url}: listed {len(rows)}, +{new}")
            if limit and stored >= limit:
                break
        if limit and stored >= limit:
            break
    log.info(f"[{key}] -> {site_key}: {stored} new docs")
    return stored


def probe_entry(key: str, n_bodies: int = 3) -> dict:
    """Page 0 of each section through the entry's filters + the newest bodies. Writes nothing."""
    cfg = PRESS_SITES[key]
    out = {"key": key, "listed": 0, "newest": "", "bodies": [], "titles": [], "error": ""}
    rows = []
    for section in cfg["sections"]:
        try:
            html = govcms._zfetch(section, headers=UA)
        except Exception as e:
            out["error"] = f"{type(e).__name__}: {e}"[:120]
            continue
        rows.extend(list_rows(html, section, False, cfg))
    out["listed"] = len(rows)
    dated = sorted((r for r in rows if r.get("date")), key=lambda r: r["date"], reverse=True)
    out["newest"] = dated[0]["date"] if dated else ""
    out["titles"] = [r["title"][:40] for r in (dated or rows)[:5]]
    for r in (dated or rows)[:n_bodies]:
        try:
            out["bodies"].append(len(body_of(govcms._zfetch(r["url"], headers=UA), cfg)))
        except Exception:
            out["bodies"].append(-1)
        time.sleep(REQUEST_DELAY)
    return out


def main():
    ap = argparse.ArgumentParser(description="Press-release sections of sub-national sites")
    ap.add_argument("--site", help="comma-separated entry keys or site keys")
    ap.add_argument("--tier", help="comma-separated press_tier values (1-5)")
    ap.add_argument("--list-sites", action="store_true")
    ap.add_argument("--list-only", action="store_true", help="metadata only, skip bodies")
    ap.add_argument("--deep", action="store_true", help="walk index_N pagination")
    ap.add_argument("--max-pages", type=int, default=30)
    ap.add_argument("--limit", type=int, default=0, help="stop after N new docs PER ENTRY (0 = unbounded)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--db")
    ap.add_argument("--probe", action="store_true",
                    help="page 0 through the entry filters + newest bodies; writes NOTHING")
    args = ap.parse_args()

    tiers = {t.strip() for t in args.tier.split(",")} if args.tier else None
    keys = {k.strip() for k in args.site.split(",")} if args.site else None
    sel = entries(tiers, keys)
    if args.list_sites:
        for k in entries(tiers, keys):
            c = PRESS_SITES[k]
            print(f"  {c['press_tier']} {k:22} -> {c['site_key']:12} {c.get('label', '')}  "
                  f"{' '.join(c['sections'])}")
        return
    if not sel:
        print("No entries selected (see --list-sites)")
        sys.exit(2)
    if args.probe:
        for k in sel:
            r = probe_entry(k)
            print(f"{k:24} listed={r['listed']:3} newest={r['newest'] or '-':10} bodies={r['bodies']} "
                  f"{r['error']}\n    " + " | ".join(r["titles"]), flush=True)
        return
    write_lock = threading.Lock()
    failed = []

    def _one(k):
        conn = init_db(args.db) if args.db else init_db()
        conn.execute("PRAGMA busy_timeout=60000")
        try:
            return k, crawl_entry(conn, k, fetch_bodies=not args.list_only, deep=args.deep,
                                  max_pages=args.max_pages, limit=args.limit,
                                  write_lock=write_lock), ""
        except Exception as e:  # one site failing must not abort the rest
            return k, 0, f"{type(e).__name__}: {e}"
        finally:
            conn.close()

    total = 0
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        for fut in as_completed([ex.submit(_one, k) for k in sel]):
            k, n, err = fut.result()
            total += n
            print(f"  [press] {k}: {'FAILED ' + err if err else f'+{n}'}", flush=True)
            if err:
                failed.append(k)
    if govcms.tripped_zones():
        print(f"[press] zones tripped this run: {', '.join(govcms.tripped_zones())}")
    print(f"[press] {len(sel)} entries, {total} new docs, {len(failed)} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
