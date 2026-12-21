/* 🔍 키워드 황금비율 판독기 (kw.1yeol.com) — 프론트엔드 코어 */
(function (global) {
  'use strict';

  var CONFIG = (typeof window !== 'undefined' && window.KW_CONFIG) || {};
  var SITE = (CONFIG.site && CONFIG.site.url) || 'https://kw.1yeol.com';
  var MAX_KEYWORD_LEN = (CONFIG.limits && CONFIG.limits.maxKeywordLen) || 40;
  var GRADE_MIN = { S: 0.20, A: 0.07, B: 0.03, C: 0.01 };
  var GRADE_LABEL = { S: '초틈새 블루오션', A: '틈새 유망', B: '경쟁 보통', C: '경쟁 치열', D: '포화' };
  var GRADE_FALLBACK_DESC = {
    S: '검색량이 문서수의 1/5 이상 — 지금 잡으면 상위 노출이 가장 쉬운 키워드예요.',
    A: '검색량 대비 문서가 적어요. 롱테일 글 1~2편으로 노려볼 만해요.',
    B: '수요와 공급이 비슷해요. 차별화된 제목·내용이면 충분히 승산 있어요.',
    C: '문서가 꽤 많아요. 더 구체적인 세부 키워드로 좁혀보세요.',
    D: '검색량보다 문서가 훨씬 많아요. 단독으로 노리기보다 하위 키워드를 찾아보세요.',
  };

  // ── 순수 함수 (API functions/api/[[path]].js와 같은 규칙) ──

  function escapeHtml(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function formatNumber(n) {
    var v = Math.round(Number(n) || 0);
    var neg = v < 0;
    var s = String(Math.abs(v)).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return (neg ? '-' : '') + s;
  }

  function formatRatio(r) {
    var v = Number(r) || 0;
    if (v >= 1) return v.toFixed(2);
    if (v >= 0.01) return v.toFixed(3);
    if (v > 0) return v.toFixed(4).replace(/0+$/, '').replace(/\.$/, '');
    return '0';
  }

  function normalizeKeyword(raw) {
    if (typeof raw !== 'string') return '';
    var s = raw
      .replace(/[\u0000-\u001f\u007f]/g, ' ')
      .replace(/[,\t\r\n]+/g, ' ')
      .replace(/\s+/g, ' ')
      .trim();
    if (!s) return '';
    if (s.length > MAX_KEYWORD_LEN) return '';
    return s;
  }

  function gradeFor(ratio, total) {
    var r = Number(ratio) || 0;
    var t = Number(total) || 0;
    var g = 'D';
    if (r >= GRADE_MIN.S) g = 'S';
    else if (r >= GRADE_MIN.A) g = 'A';
    else if (r >= GRADE_MIN.B) g = 'B';
    else if (r >= GRADE_MIN.C) g = 'C';
    if (t < 100 && (g === 'S' || g === 'A')) g = 'B';
    return g;
  }

  function gradeInfo(id) {
    var list = (CONFIG.grades || []);
    for (var i = 0; i < list.length; i++) {
      if (list[i] && list[i].id === id) return list[i];
    }
    return { id: id, label: GRADE_LABEL[id] || '', desc: GRADE_FALLBACK_DESC[id] || '' };
  }

  // 등급 미터(0~100%) 위 마커 위치: 구간 비율 S 1.6 / A 1.2 / B 0.9 / C 0.7 / D 0.9
  function markerPercent(ratio) {
    var r = Math.max(0, Number(ratio) || 0);
    if (r < 0.01) return Math.min(17, (r / 0.01) * 17);
    if (r < 0.03) return 17 + ((r - 0.01) / 0.02) * 13.2;
    if (r < 0.07) return 30.2 + ((r - 0.03) / 0.04) * 17;
    if (r < 0.20) return 47.2 + ((r - 0.07) / 0.13) * 22.6;
    return 69.8 + Math.min(1, (r - 0.20) / 0.30) * 30.2;
  }

  function parseQueryKeyword(search) {
    var s = String(search || '').replace(/^\?/, '');
    var parts = s.split('&');
    for (var i = 0; i < parts.length; i++) {
      var kv = parts[i].split('=');
      if (kv[0] === 'q' || kv[0] === 'keyword') {
        try {
          return normalizeKeyword(decodeURIComponent(kv.slice(1).join('=').replace(/\+/g, ' ')));
        } catch (e) {
          return '';
        }
      }
    }
    return '';
  }

  function shareUrl(keyword) {
    return SITE.replace(/\/+$/, '') + '/?q=' + encodeURIComponent(keyword);
  }

  function buildCopyText(result, related) {
    var r = result || {};
    var lines = [];
    lines.push('[키워드 황금비율 판독기] ' + r.keyword);
    lines.push('· 월검색량: PC ' + formatNumber(r.pc) + '회 / 모바일 ' + formatNumber(r.mobile) + '회 / 합계 ' + formatNumber(r.total) + '회');
    lines.push('· 블로그 문서수: ' + formatNumber(r.blogDocs) + '건');
    lines.push('· 황금비율: ' + formatRatio(r.ratio) + ' (월검색량 ÷ 블로그 문서수)');
    lines.push('· 포화도 등급: ' + r.grade + ' · ' + (r.gradeLabel || GRADE_LABEL[r.grade] || ''));
    if (r.compIdx) lines.push('· 검색광고 경쟁: ' + r.compIdx);
    if (related && related.length) {
      lines.push('· 연관 키워드 TOP ' + related.length + ':');
      for (var i = 0; i < related.length; i++) {
        var it = related[i];
        lines.push('  ' + (i + 1) + '. ' + it.keyword + ' — 합계 ' + formatNumber(it.total) + '회 (PC ' + formatNumber(it.pc) + ' / 모바일 ' + formatNumber(it.mobile) + ')');
      }
    }
    lines.push(shareUrl(r.keyword));
    return lines.join('\n');
  }

  function csvCell(v) {
    var s = String(v == null ? '' : v);
    if (/[",\n\r]/.test(s)) return '"' + s.replace(/"/g, '""') + '"';
    return s;
  }

  function buildCsv(result, related) {
    var r = result || {};
    var rows = [];
    rows.push(['키워드', r.keyword]);
    rows.push(['PC 월검색량', r.pc]);
    rows.push(['모바일 월검색량', r.mobile]);
    rows.push(['월검색량 합계', r.total]);
    rows.push(['블로그 문서수', r.blogDocs]);
    rows.push(['황금비율(검색량÷문서수)', r.ratio]);
    rows.push(['포화도 등급', r.grade]);
    rows.push(['등급 이름', r.gradeLabel || GRADE_LABEL[r.grade] || '']);
    rows.push(['검색광고 경쟁', r.compIdx || '']);
    rows.push(['월평균 클릭 PC', r.avgPcClicks || 0]);
    rows.push(['월평균 클릭 모바일', r.avgMobileClicks || 0]);
    rows.push(['조회 시각(UTC)', r.fetchedAt || '']);
    rows.push(['공유 링크', shareUrl(r.keyword)]);
    rows.push([]);
    rows.push(['순위', '연관 키워드', 'PC 월검색량', '모바일 월검색량', '합계']);
    for (var i = 0; i < (related || []).length; i++) {
      var it = related[i];
      rows.push([i + 1, it.keyword, it.pc, it.mobile, it.total]);
    }
    return rows.map(function (row) { return row.map(csvCell).join(','); }).join('\r\n');
  }

  // ── DOM (브라우저에서만 실행) ──

  function init() {
    if (typeof document === 'undefined') return;
    var $ = function (id) { return document.getElementById(id); };
    var input = $('kw-input');
    var form = $('search-form');
    var submitBtn = $('kw-submit');
    var errorBox = $('kw-error');
    var resultSection = $('result');
    var state = { result: null, related: [], board: null, boardTab: 'niche' };

    function showError(msg) {
      if (!errorBox) return;
      errorBox.textContent = msg;
      errorBox.hidden = false;
    }
    function clearError() {
      if (!errorBox) return;
      errorBox.textContent = '';
      errorBox.hidden = true;
    }
    function setLoading(on) {
      if (!submitBtn) return;
      submitBtn.disabled = !!on;
      submitBtn.textContent = on ? '판독 중…' : '황금비율 판독';
    }

    function renderResult(data) {
      var r = data.result || {};
      var related = data.related || [];
      state.result = r;
      state.related = related;
      clearError();

      $('result-keyword').textContent = r.keyword;
      var badge = $('cache-badge');
      if (badge) {
        badge.hidden = false;
        badge.textContent = data.cached ? '7일 캐시' : '방금 조회';
      }
      var pill = $('grade-pill');
      var g = r.grade || 'D';
      pill.setAttribute('data-grade', g);
      $('grade-letter').textContent = g;
      var info = gradeInfo(g);
      $('grade-label').textContent = r.gradeLabel || info.label || GRADE_LABEL[g] || '';
      $('ratio-value').textContent = formatRatio(r.ratio);
      $('grade-desc').textContent = info.desc || GRADE_FALLBACK_DESC[g] || '';

      var segs = document.querySelectorAll('.meter-seg');
      for (var i = 0; i < segs.length; i++) {
        segs[i].classList.toggle('is-active', segs[i].textContent.trim() === g);
      }
      var marker = $('meter-marker');
      if (marker) marker.style.left = markerPercent(r.ratio).toFixed(1) + '%';

      $('stat-pc').textContent = formatNumber(r.pc) + '회';
      $('stat-mobile').textContent = formatNumber(r.mobile) + '회';
      $('stat-total').textContent = formatNumber(r.total) + '회';
      $('stat-blog').textContent = formatNumber(r.blogDocs) + '건';
      $('stat-comp').textContent = r.compIdx || '—';
      $('stat-clicks').textContent = formatNumber((Number(r.avgPcClicks) || 0) + (Number(r.avgMobileClicks) || 0)) + '회';

      var body = $('related-body');
      var html = '';
      for (var j = 0; j < related.length; j++) {
        var it = related[j];
        html += '<tr>' +
          '<td class="rank">' + (j + 1) + '</td>' +
          '<td><button type="button" class="rel-keyword-btn" data-keyword="' + escapeHtml(it.keyword) + '">' + escapeHtml(it.keyword) + '</button></td>' +
          '<td class="num">' + formatNumber(it.pc) + '</td>' +
          '<td class="num">' + formatNumber(it.mobile) + '</td>' +
          '<td class="num"><strong>' + formatNumber(it.total) + '</strong></td>' +
          '<td><button type="button" class="mini-analyze" data-keyword="' + escapeHtml(it.keyword) + '">분석</button></td>' +
          '</tr>';
      }
      body.innerHTML = html;
      $('related-empty').hidden = related.length > 0;
      $('result-foot').textContent = '기준: 네이버 검색광고 키워드도구 월간 평균 · 네이버 블로그 검색 문서수 · 결과 캐시 7일';

      resultSection.hidden = false;
      var fb = $('copy-feedback');
      if (fb) fb.textContent = '';
    }

    function renderBoardRow(it, idx) {
      var g = it.grade || gradeFor(it.ratio, it.total);
      var lookups = it.source === 'seed'
        ? '<span class="src-seed">추천</span>'
        : '<span class="lookups">' + formatNumber(it.lookups) + '회</span>';
      return '<tr>' +
        '<td class="rank">' + (idx + 1) + '</td>' +
        '<td><button type="button" class="board-keyword-btn" data-keyword="' + escapeHtml(it.keyword) + '">' + escapeHtml(it.keyword) + '</button></td>' +
        '<td class="num"><strong>' + formatRatio(it.ratio) + '</strong></td>' +
        '<td><span class="grade-dot" data-grade="' + escapeHtml(g) + '">' + escapeHtml(g) + '</span></td>' +
        '<td class="num">' + formatNumber(it.total) + '회</td>' +
        '<td>' + lookups + '</td>' +
        '</tr>';
    }

    function renderBoard(data) {
      state.board = data;
      var niche = data.niche || [];
      var popular = data.popular || [];
      $('board-niche').innerHTML = niche.map(renderBoardRow).join('');
      $('board-popular').innerHTML = popular.map(renderBoardRow).join('');
      $('board-popular-empty').hidden = popular.length > 0;
      var seedCount = niche.filter(function (x) { return x.source === 'seed'; }).length;
      $('board-meta').textContent = '기준일 ' + (data.day || '') + ' · 누적 조회 키워드 ' + formatNumber(data.keywordCount || 0) +
        '개' + (seedCount ? ' · 추천 씨앗 키워드 ' + seedCount + '개 포함(2026-12-21 실측)' : '');
    }

    function setBoardTab(tab) {
      state.boardTab = tab === 'popular' ? 'popular' : 'niche';
      var isNiche = state.boardTab === 'niche';
      $('board-niche-table').hidden = !isNiche;
      $('board-popular-table').hidden = isNiche;
      $('board-popular-empty').hidden = !(state.boardTab === 'popular' && !(state.board && (state.board.popular || []).length));
      $('tab-niche').classList.toggle('is-active', isNiche);
      $('tab-popular').classList.toggle('is-active', !isNiche);
      $('tab-niche').setAttribute('aria-selected', isNiche ? 'true' : 'false');
      $('tab-popular').setAttribute('aria-selected', isNiche ? 'false' : 'true');
    }

    function loadTrending() {
      return fetch('/api/trending', { headers: { Accept: 'application/json' } })
        .then(function (res) { return res.json(); })
        .then(function (data) { if (data && data.ok) renderBoard(data); })
        .catch(function () { /* 보드 실패는 조용히 무시 */ });
    }

    function setKeywordInUrl(kw) {
      try {
        var url = '/?q=' + encodeURIComponent(kw);
        if (window.history && window.history.replaceState) window.history.replaceState(null, '', url);
      } catch (e) { /* noop */ }
    }

    function analyze(kwRaw) {
      var kw = normalizeKeyword(kwRaw);
      if (!kw) {
        showError('키워드는 1~' + MAX_KEYWORD_LEN + '자로 입력해 주세요.');
        return;
      }
      input.value = kw;
      clearError();
      setLoading(true);
      fetch('/api/analyze?keyword=' + encodeURIComponent(kw), { headers: { Accept: 'application/json' } })
        .then(function (res) {
          return res.json().catch(function () { return { ok: false, error: 'server_error' }; }).then(function (data) {
            return { status: res.status, data: data };
          });
        })
        .then(function (out) {
          var data = out.data || {};
          if (out.status === 200 && data.ok) {
            renderResult(data);
            setKeywordInUrl(kw);
            if (resultSection.scrollIntoView) resultSection.scrollIntoView({ behavior: 'smooth', block: 'start' });
            loadTrending();
          } else {
            showError(data.message || '판독에 실패했어요. 잠시 후 다시 시도해 주세요.');
          }
        })
        .catch(function () {
          showError('네트워크 연결을 확인하고 다시 시도해 주세요.');
        })
        .then(function () { setLoading(false); });
    }

    function copyResult() {
      if (!state.result) return;
      var text = buildCopyText(state.result, state.related);
      var fb = $('copy-feedback');
      function done() { if (fb) { fb.textContent = '복사했어요!'; setTimeout(function () { if (fb) fb.textContent = ''; }, 2200); } }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done).catch(function () { fallbackCopy(text); done(); });
      } else {
        fallbackCopy(text);
        done();
      }
    }

    function fallbackCopy(text) {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand('copy'); } catch (e) { /* noop */ }
      document.body.removeChild(ta);
    }

    function downloadCsv() {
      if (!state.result) return;
      var csv = '\uFEFF' + buildCsv(state.result, state.related);
      var blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
      var url = URL.createObjectURL(blob);
      var a = document.createElement('a');
      a.href = url;
      a.download = 'kw-' + state.result.keyword.replace(/\s+/g, '_') + '.csv';
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
    }

    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      analyze(input.value);
    });

    document.addEventListener('click', function (ev) {
      var t = ev.target;
      while (t && t !== document) {
        if (t.getAttribute && t.getAttribute('data-keyword')) {
          analyze(t.getAttribute('data-keyword'));
          return;
        }
        t = t.parentNode;
      }
      if (ev.target && ev.target.id === 'btn-copy') copyResult();
      if (ev.target && ev.target.id === 'btn-csv') downloadCsv();
      if (ev.target && ev.target.id === 'tab-niche') setBoardTab('niche');
      if (ev.target && ev.target.id === 'tab-popular') setBoardTab('popular');
    });

    var initial = parseQueryKeyword(window.location ? window.location.search : '');
    if (initial) {
      input.value = initial;
      analyze(initial);
    }
    loadTrending();
    document.documentElement.setAttribute('data-ready', '1');
  }

  global.KWCore = {
    escapeHtml: escapeHtml,
    formatNumber: formatNumber,
    formatRatio: formatRatio,
    normalizeKeyword: normalizeKeyword,
    gradeFor: gradeFor,
    gradeInfo: gradeInfo,
    markerPercent: markerPercent,
    parseQueryKeyword: parseQueryKeyword,
    shareUrl: shareUrl,
    buildCopyText: buildCopyText,
    buildCsv: buildCsv,
    csvCell: csvCell,
  };

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
  }
})(typeof window !== 'undefined' ? window : globalThis);
