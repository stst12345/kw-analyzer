/* 📚 황금키워드 날짜별 모음 (kw.1yeol.com/golden/) — 프론트엔드 */
(function () {
  'use strict';

  var DATA_BASE = '/data/golden/';
  var $ = function (id) { return document.getElementById(id); };

  function escapeHtml(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function formatNumber(n) {
    if (n === null || n === undefined || n === '') return '—';
    var v = Math.round(Number(n));
    if (!isFinite(v)) return '—';
    var neg = v < 0;
    var s = String(Math.abs(v)).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return (neg ? '-' : '') + s;
  }

  function formatRatio(r) {
    if (r === null || r === undefined || r === '') return '—';
    var v = Number(r);
    if (!isFinite(v)) return '—';
    if (v >= 1) return v.toFixed(2);
    if (v >= 0.01) return v.toFixed(3);
    if (v > 0) return v.toFixed(4).replace(/0+$/, '').replace(/\.$/, '');
    return '0';
  }

  function sourceLabel(it) {
    var src = it.source || '미분류';
    if (src === '주제별' && it.topic) return '주제별 · ' + it.topic;
    return src;
  }

  function renderRow(it) {
    var metaBits = [];
    if (it.note) metaBits.push(it.note);
    metaBits.push(sourceLabel(it));
    var ratioCell = it.ratio !== null && it.ratio !== undefined
      ? '<strong>' + escapeHtml(formatRatio(it.ratio)) + '</strong>'
      : '<span class="gk-muted">—</span>';
    var url = '/?q=' + encodeURIComponent(it.keyword);
    return '<tr data-cat="' + escapeHtml(it.category) + '">' +
      '<td class="rank">' + escapeHtml(it.rank) + '</td>' +
      '<td class="gk-kw"><strong class="gk-keyword">' + escapeHtml(it.keyword) + '</strong>' +
      '<span class="gk-meta">' + escapeHtml(metaBits.join(' · ')) + '</span></td>' +
      '<td class="num" data-label="월검색량">' + escapeHtml(formatNumber(it.search)) + '</td>' +
      '<td class="num" data-label="문서수">' + escapeHtml(formatNumber(it.docs)) + '</td>' +
      '<td class="num" data-label="황금비율">' + ratioCell + '</td>' +
      '<td class="gk-actions">' +
      '<a class="mini-analyze" href="' + escapeHtml(url) + '" data-analyze="' + escapeHtml(it.keyword) + '">분석</a>' +
      '<button type="button" class="mini-copy" data-copy="' + escapeHtml(it.keyword) + '">복사</button>' +
      '</td></tr>';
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

  function copyText(text, done) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(function () { fallbackCopy(text); done(); });
    } else {
      fallbackCopy(text);
      done();
    }
  }

  function init() {
    var body = $('golden-body');
    if (!body) return;

    var select = $('date-select');
    var chipWrap = $('category-chips');
    var searchInput = $('golden-search');
    var statusEl = $('golden-status');
    var dateSummary = $('date-summary');
    var listTitle = $('list-title');
    var listCount = $('list-count');
    var emptyEl = $('golden-empty');

    var state = {
      index: null,
      categories: [],
      dates: [],
      latest: null,
      date: null,
      cat: 'all',
      query: '',
      items: [],
      searchTimer: null,
    };

    function readUrl() {
      var out = { date: null, cat: 'all', q: '' };
      try {
        var params = new URLSearchParams(window.location.search);
        var d = params.get('date');
        if (d && /^\d{4}-\d{2}-\d{2}$/.test(d)) out.date = d;
        var c = params.get('cat');
        if (c) out.cat = c;
        var q = params.get('q');
        if (q) out.q = q.slice(0, 40);
      } catch (e) { /* noop */ }
      return out;
    }

    function updateUrl() {
      try {
        var parts = [];
        if (state.date) parts.push('date=' + encodeURIComponent(state.date));
        if (state.cat && state.cat !== 'all') parts.push('cat=' + encodeURIComponent(state.cat));
        if (state.query) parts.push('q=' + encodeURIComponent(state.query));
        var url = window.location.pathname + (parts.length ? '?' + parts.join('&') : '');
        if (window.history && window.history.replaceState) window.history.replaceState(null, '', url);
      } catch (e) { /* noop */ }
    }

    function categoryLabel(id) {
      for (var i = 0; i < state.categories.length; i++) {
        if (state.categories[i].id === id) return state.categories[i].label;
      }
      return id;
    }

    function renderChips(counts) {
      if (!chipWrap) return;
      var html = '<button type="button" class="filter-chip' + (state.cat === 'all' ? ' is-active' : '') +
        '" data-cat="all" aria-pressed="' + (state.cat === 'all' ? 'true' : 'false') + '">전체 ' +
        '<span class="chip-count">' + formatNumber(state.items.length) + '</span></button>';
      for (var i = 0; i < state.categories.length; i++) {
        var c = state.categories[i];
        var active = state.cat === c.id;
        html += '<button type="button" class="filter-chip' + (active ? ' is-active' : '') +
          '" data-cat="' + escapeHtml(c.id) + '" aria-pressed="' + (active ? 'true' : 'false') +
          '" title="' + escapeHtml(c.desc || '') + '">' + escapeHtml(c.label) +
          ' <span class="chip-count">' + formatNumber(counts ? counts[c.id] || 0 : 0) + '</span></button>';
      }
      chipWrap.innerHTML = html;
    }

    function filteredItems() {
      var q = state.query.trim().toLowerCase();
      return state.items.filter(function (it) {
        if (state.cat !== 'all' && it.category !== state.cat) return false;
        if (q && String(it.keyword).toLowerCase().indexOf(q) === -1) return false;
        return true;
      });
    }

    function renderRows() {
      var list = filteredItems();
      var html = '';
      for (var i = 0; i < list.length; i++) html += renderRow(list[i]);
      body.innerHTML = html;
      if (emptyEl) emptyEl.hidden = list.length > 0;
      var total = state.items.length;
      if (listCount) listCount.textContent = formatNumber(list.length) + '개';
      if (statusEl) {
        var q = state.query.trim();
        if (q) {
          statusEl.textContent = '‘' + q + '’ 검색 결과 ' + formatNumber(list.length) + '개 · 전체 ' + formatNumber(total) + '개';
        } else if (state.cat !== 'all') {
          statusEl.textContent = categoryLabel(state.cat) + ' ' + formatNumber(list.length) + '개 · 전체 ' + formatNumber(total) + '개';
        } else {
          statusEl.textContent = '전체 ' + formatNumber(total) + '개 중 ' + formatNumber(list.length) + '개 표시';
        }
      }
      updateUrl();
    }

    function renderAll() {
      if (dateSummary) {
        dateSummary.textContent = (state.date === state.latest ? '최신 ' : '') + state.date + ' · ' + formatNumber(state.items.length) + '개';
      }
      if (listTitle) listTitle.textContent = state.date + ' 황금키워드 ' + formatNumber(state.items.length) + '개';
      renderChips(state.dateMeta ? state.dateMeta.categories : null);
      renderRows();
    }

    function setChipsActive() {
      if (!chipWrap) return;
      var btns = chipWrap.querySelectorAll('.filter-chip');
      for (var i = 0; i < btns.length; i++) {
        var on = btns[i].getAttribute('data-cat') === state.cat;
        btns[i].classList.toggle('is-active', on);
        btns[i].setAttribute('aria-pressed', on ? 'true' : 'false');
      }
    }

    function loadDate(date) {
      if (state.index && date !== state.latest) {
        var found = null;
        for (var i = 0; i < state.dates.length; i++) {
          if (state.dates[i].date === date) { found = state.dates[i]; break; }
        }
        if (!found) date = state.latest;
      }
      state.date = date;
      if (select) select.value = date;
      if (state.index && state.index.dates) {
        for (var j = 0; j < state.index.dates.length; j++) {
          if (state.index.dates[j].date === date) state.dateMeta = state.index.dates[j];
        }
      }
      if (statusEl) statusEl.textContent = '불러오는 중…';
      return fetch(DATA_BASE + encodeURIComponent(date) + '.json', { headers: { Accept: 'application/json' } })
        .then(function (res) {
          if (!res.ok) throw new Error('http_' + res.status);
          return res.json();
        })
        .then(function (data) {
          state.items = (data && data.items) || [];
          renderAll();
        })
        .catch(function () {
          if (statusEl) statusEl.textContent = '데이터를 불러오지 못했어요. 잠시 후 새로고침해 주세요.';
        });
    }

    function populateSelect() {
      if (!select || !state.index) return;
      var opts = '';
      for (var i = state.dates.length - 1; i >= 0; i--) {
        var d = state.dates[i];
        opts += '<option value="' + escapeHtml(d.date) + '">' + escapeHtml(d.date) + ' · ' + formatNumber(d.count) + '개</option>';
      }
      select.innerHTML = opts;
    }

    // ── 이벤트 ──
    if (select) {
      select.addEventListener('change', function () {
        loadDate(select.value);
      });
    }
    if (chipWrap) {
      chipWrap.addEventListener('click', function (ev) {
        var t = ev.target;
        while (t && t !== chipWrap) {
          if (t.getAttribute && t.getAttribute('data-cat')) {
            state.cat = t.getAttribute('data-cat');
            setChipsActive();
            renderRows();
            return;
          }
          t = t.parentNode;
        }
      });
    }
    if (searchInput) {
      searchInput.addEventListener('input', function () {
        if (state.searchTimer) clearTimeout(state.searchTimer);
        state.searchTimer = setTimeout(function () {
          state.query = searchInput.value || '';
          renderRows();
        }, 100);
      });
      searchInput.addEventListener('search', function () {
        state.query = searchInput.value || '';
        renderRows();
      });
    }
    body.addEventListener('click', function (ev) {
      var t = ev.target;
      while (t && t !== body) {
        if (t.classList && t.classList.contains('mini-copy')) {
          var text = t.getAttribute('data-copy') || '';
          copyText(text, function () {
            if (t.getAttribute('data-copied') === '1') return;
            var old = t.textContent;
            t.setAttribute('data-copied', '1');
            t.textContent = '복사됨';
            setTimeout(function () {
              t.removeAttribute('data-copied');
              t.textContent = old;
            }, 1500);
          });
          return;
        }
        t = t.parentNode;
      }
    });

    // ── 시작 ──
    var urlState = readUrl();
    if (searchInput && urlState.q) { searchInput.value = urlState.q; state.query = urlState.q; }
    if (urlState.cat) state.cat = urlState.cat;

    fetch(DATA_BASE + 'index.json', { headers: { Accept: 'application/json' } })
      .then(function (res) {
        if (!res.ok) throw new Error('http_' + res.status);
        return res.json();
      })
      .then(function (index) {
        state.index = index;
        state.categories = index.categories || [];
        state.dates = index.dates || [];
        state.latest = index.latest;
        var validCat = state.cat === 'all';
        for (var i = 0; i < state.categories.length; i++) if (state.categories[i].id === state.cat) validCat = true;
        if (!validCat) state.cat = 'all';
        populateSelect();
        var startDate = urlState.date || state.latest;
        return loadDate(startDate);
      })
      .catch(function () {
        if (statusEl) statusEl.textContent = '데이터를 불러오지 못했어요. 잠시 후 새로고침해 주세요.';
      })
      .then(function () {
        document.documentElement.setAttribute('data-ready', '1');
      });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
