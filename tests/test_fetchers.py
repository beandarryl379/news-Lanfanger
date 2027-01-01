from __future__ import annotations

import pytest

from app.config import now_beijing
from app.fetchers import FetchError, parse_csrc_payload, parse_html_items


def test_parse_csrc_payload_uses_display_time_and_absolute_url():
    payload = {
        "data": {
            "results": [
                {
                    "title": "中国证监会发布《证券市场先行赔付指导意见》",
                    "memo": "指导意见自公布之日起施行。",
                    "url": "//www.csrc.gov.cn/csrc/c100028/c7681676/content.shtml",
                    "publishedTime": 1798677017000,
                    "publishedTimeStr": "2026-12-31 16:30:17",
                    "manuscriptId": "7681676",
                }
            ]
        }
    }
    items = parse_csrc_payload(payload, now_beijing())

    assert len(items) == 1
    assert items[0].url == "https://www.csrc.gov.cn/csrc/c100028/c7681676/content.shtml"
    assert items[0].published.isoformat() == "2026-12-31T16:30:17+08:00"
    assert items[0].summary == "指导意见自公布之日起施行。"
    assert items[0].external_id == "7681676"


def test_parse_csrc_payload_rejects_unexpected_shape():
    with pytest.raises(FetchError):
        parse_csrc_payload({"data": {"results": "invalid"}}, now_beijing())


def test_parse_mof_html_list_keeps_title_and_date():
    html = (
        '<ul class="xwfb_listbox"><li>'
        '<a href="https://gss.mof.gov.cn/a.htm">国务院关税税则委员会关于调整加征关税措施的公告</a>'
        '<span>2026-12-31</span></li></ul>'
    )
    source = {
        "url": "https://www.mof.gov.cn/zhengwuxinxi/caizhengxinwen/",
        "item_selector": "ul.xwfb_listbox li",
        "link_selector": "a",
        "title_selector": "a",
        "date_selector": "span",
    }
    items = parse_html_items(html, source, now_beijing())

    assert len(items) == 1
    assert items[0].url == "https://gss.mof.gov.cn/a.htm"
    assert items[0].title == "国务院关税税则委员会关于调整加征关税措施的公告"
    assert items[0].published.isoformat() == "2026-12-31T00:00:00+08:00"


def test_parse_safe_html_uses_full_title_attribute_when_truncated():
    html = (
        '<div class="list_conr"><ul><li>'
        '<dt><a href="/safe/2026/1230/28308.html" title="国家外汇管理局副局长就外债数据答记者问">'
        '国家外汇管理局副局长就外债数据答记者...</a></dt>'
        '<dd>2026-12-30</dd></li></ul></div>'
    )
    source = {
        "url": "https://www.safe.gov.cn/safe/whxw/index.html",
        "item_selector": "div.list_conr ul li",
        "link_selector": "dt a",
        "title_selector": "dt a",
        "date_selector": "dd",
    }
    items = parse_html_items(html, source, now_beijing())

    assert len(items) == 1
    assert items[0].title == "国家外汇管理局副局长就外债数据答记者问"
    assert items[0].url == "https://www.safe.gov.cn/safe/2026/1230/28308.html"
    assert items[0].published.isoformat() == "2026-12-30T00:00:00+08:00"
