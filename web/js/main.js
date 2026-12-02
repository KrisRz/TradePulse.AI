/* TradePulse.AI — page behaviour
   Reads the system's own read-only status API and renders what it says.
   Nothing on this page is hard-coded market data. */
(function () {
  'use strict';

  var STATUS_API = '/api/state';          // same-origin, behind CloudFront
  var REFRESH_MS = 5 * 60 * 1000;

  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var nf2 = new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  var $ = function (id) { return document.getElementById(id); };

  var bot = null;     // kept so the live price can re-mark equity between polls
  var GBP = '\u00A3';

  /* ── helpers ────────────────────────────────────────────── */
  function relTime(iso) {
    var t = Date.parse(String(iso).replace(' ', 'T'));
    if (isNaN(t)) return '';
    var mins = Math.round((Date.now() - t) / 60000);
    if (mins < 2) return 'just now';
    if (mins < 60) return mins + ' min ago';
    var h = Math.round(mins / 60);
    if (h < 48) return h + 'h ago';
    return Math.round(h / 24) + 'd ago';
  }

  function bps(x) {
    // slippage is a fraction; basis points read better than five decimals
    return (x * 10000).toFixed(1) + ' bps';
  }

  /* ── the live channel: paper book on Kraken XBT/GBP ─────── */
  function renderBot(v) {
    bot = v;

    var posEl = $('mPosition');
    if (posEl) {
      posEl.textContent = v.position_label || '—';
      posEl.setAttribute('data-pos',
        v.position > 0 ? 'long' : v.position < 0 ? 'short' : 'flat');
    }
    // The book keeps the last entry price after a position closes. Showing it
    // next to FLAT would read as a position that is not there.
    if ($('mEntry')) {
      $('mEntry').textContent = v.position && v.entry_fill
        ? GBP + nf2.format(v.entry_fill) : '—';
    }
    if ($('mPosNote')) {
      $('mPosNote').textContent = v.position
        ? 'The position above is open right now; equity is marked to the live '
          + 'price, not to the last close.'
        : 'The bot is flat right now, so there is nothing to mark: equity is the '
          + 'cash its last closed trade left.';
    }
    if ($('mExposure')) {
      $('mExposure').textContent = v.exposure
        ? Math.round(v.exposure * 100) + '% of the account' : '—';
    }
    if ($('mTrades')) {
      $('mTrades').textContent = (v.closed_trades === undefined || v.closed_trades === null)
        ? '—' : String(v.closed_trades);
    }
    if ($('mKill')) {
      var halted = v.killswitch && v.killswitch.halted;
      $('mKill').textContent = halted ? 'HALTED' : 'armed';
      $('mKill').style.color = halted ? 'var(--down)' : 'var(--up)';
    }

    if ($('stateAge')) $('stateAge').textContent = 'updated ' + relTime(v.updated_at);

    markEquity(null);
  }

  // Equity is (cash + qty × price). Marking it to the live price rather than
  // the last close is the difference between a number and a live number.
  function markEquity(livePrice) {
    if (!bot || !$('mEquity')) return;
    var px = livePrice || bot.last_price;
    if (!px) return;

    var eq = (bot.cash || 0) + (bot.qty || 0) * px;
    var initial = bot.initial_capital || 0;
    $('mEquity').textContent = GBP + nf2.format(eq);

    var ret = initial ? (eq / initial - 1) * 100 : 0;
    $('mEquity').style.color = ret > 0 ? 'var(--up)' : ret < 0 ? 'var(--down)' : '';
  }

  window.TP_MARK = markEquity;   // chart.js calls this on every price tick

  /* ── execution record of the closed demo-venue channel ──── */
  function renderExecution(archive) {
    var fills = archive && archive.fills;
    var gate = (archive && archive.gate) || {};
    if (!fills || !fills.length) return;

    // Medians over the whole record, not the latest fill: the channel is
    // closed, so the honest summary is all of it.
    function median(xs) {
      var a = xs.slice().sort(function (x, y) { return x - y; });
      var n = a.length;
      return n % 2 ? a[(n - 1) / 2] : (a[n / 2 - 1] + a[n / 2]) / 2;
    }
    var assumed = median(fills.map(function (f) { return Math.abs(f.slippage_assumed || 0); }));
    var actual = median(fills.map(function (f) { return Math.abs(f.slippage_actual || 0); }));

    if ($('slipAssumed')) $('slipAssumed').textContent = bps(assumed);
    if ($('slipActual')) $('slipActual').textContent = bps(actual);
    if ($('slipRatio') && assumed) {
      $('slipRatio').textContent = (actual / assumed).toFixed(1) + '× the assumption, median of '
        + fills.length + ' fills';
    }
    if ($('gateCount')) {
      $('gateCount').textContent = gate.collected + ' of ' + gate.required + ' fills collected';
    }

    var body = $('fillsBody');
    if (!body) return;
    body.textContent = '';
    fills.forEach(function (x) {
      var tr = document.createElement('tr');
      [
        x.order_id,
        String(x.time || '').slice(0, 16),
        x.qty,
        x.assumed_price ? '$' + nf2.format(x.assumed_price) : '—',
        x.actual_price ? '$' + nf2.format(x.actual_price) : '—',
        bps(x.slippage_actual || 0)
      ].forEach(function (val, i) {
        var cell = document.createElement(i === 0 ? 'th' : 'td');
        if (i === 0) cell.setAttribute('scope', 'row');
        cell.textContent = val;
        tr.appendChild(cell);
      });
      body.appendChild(tr);
    });
    var wrap = $('fillsWrap');
    if (wrap) wrap.hidden = false;
  }

  /* ── the score: bot against holding bitcoin ─────────────── */
  var scoreChart = null, scoreBot = null, scoreHold = null;

  function pct(x, digits) {
    var d = digits === undefined ? 1 : digits;
    return (x > 0 ? '+' : x < 0 ? '\u2212' : '') + Math.abs(x).toFixed(d) + '%';
  }
  function setSigned(id, value, digits) {
    var el = $(id);
    if (!el) return;
    el.textContent = pct(value, digits);
    el.setAttribute('data-sign', value > 0 ? 'pos' : value < 0 ? 'neg' : 'flat');
  }
  // Largest fall from a running peak, as a negative percentage.
  function deepestFall(values) {
    var peak = -Infinity, worst = 0;
    values.forEach(function (v) {
      if (v > peak) peak = v;
      if (peak > 0 && v / peak - 1 < worst) worst = v / peak - 1;
    });
    return worst * 100;
  }
  function dayOf(bar) {
    var ms = Date.parse(String(bar).replace(' ', 'T'));
    return isNaN(ms) ? null : Math.floor(ms / 1000);
  }

  function renderScore(history, b) {
    var rows = (history || []).filter(function (h) {
      return isFinite(+h.price) && isFinite(+h.equity) && dayOf(h.bar) !== null;
    });
    if (rows.length < 2 || !b || !b.initial_capital) return;

    var start = +b.initial_capital, p0 = +rows[0].price;
    var botPct = rows.map(function (h) { return (+h.equity / start - 1) * 100; });
    var holdPct = rows.map(function (h) { return (+h.price / p0 - 1) * 100; });
    var last = rows.length - 1;
    var inMarket = rows.filter(function (h) { return +h.position !== 0; }).length;
    var since = String(rows[0].bar).slice(0, 10);

    setSigned('scBot', botPct[last], 2);
    setSigned('scHold', holdPct[last], 2);
    if ($('scBotNote')) $('scBotNote').textContent = 'since ' + since + ', after fees';
    if ($('scHoldNote')) $('scHoldNote').textContent = 'same start, never selling';
    if ($('scDd')) {
      $('scDd').textContent = pct(deepestFall(rows.map(function (h) { return +h.equity; })));
    }
    if ($('scDdNote')) {
      $('scDdNote').textContent = 'bot \u2014 holding fell '
        + pct(deepestFall(rows.map(function (h) { return +h.price; })));
    }
    if ($('scDays')) $('scDays').textContent = inMarket + ' of ' + rows.length;

    // the one start condition that moves every day
    var item = $('roadEquity');
    if (item) {
      var eq = +rows[last].equity, met = eq > start;
      item.setAttribute('data-state', met ? 'met' : 'open');
      $('roadEquityTag').textContent = met ? 'met' : 'not yet';
      $('roadEquityNote').textContent = (met
        ? 'Now ' + GBP + nf2.format(eq) + '. '
        : 'Now ' + GBP + nf2.format(eq) + ', ' + GBP + nf2.format(start - eq) + ' short. ')
        + 'A comfort condition, not proof of an edge: it keeps the pilot from '
        + 'starting at a bad moment.';
    }

    var host = $('scoreHost');
    if (!host || !window.LightweightCharts) return;
    if (!scoreChart) {
      scoreChart = LightweightCharts.createChart(host, {
        width: host.clientWidth, height: host.clientHeight,
        layout: { background: { type: 'solid', color: '#0E141B' }, textColor: '#8FA3B5',
                  fontFamily: "'Plex Mono', ui-monospace, monospace", fontSize: 11 },
        grid: { vertLines: { color: '#141D26' }, horzLines: { color: '#141D26' } },
        rightPriceScale: { borderColor: '#1B2733', scaleMargins: { top: 0.16, bottom: 0.16 } },
        timeScale: { borderColor: '#1B2733', fixLeftEdge: true, fixRightEdge: true },
        handleScroll: false, handleScale: false,
        crosshair: { mode: LightweightCharts.CrosshairMode.Magnet },
        localization: { priceFormatter: function (p) { return pct(p); } }
      });
      scoreHold = scoreChart.addLineSeries({ color: '#8A7BE8', lineWidth: 2,
        priceLineVisible: false, lastValueVisible: true });
      scoreBot = scoreChart.addLineSeries({ color: '#C18500', lineWidth: 3,
        priceLineVisible: false, lastValueVisible: true });
      scoreBot.createPriceLine({ price: 0, color: '#5B6E80', lineWidth: 1, lineStyle: 2,
        axisLabelVisible: false });
      if (window.ResizeObserver) {
        new ResizeObserver(function () {
          scoreChart.applyOptions({ width: host.clientWidth, height: host.clientHeight });
          scoreChart.timeScale().fitContent();
        }).observe(host);
      }
    }
    scoreHold.setData(rows.map(function (h, i) { return { time: dayOf(h.bar), value: holdPct[i] }; }));
    scoreBot.setData(rows.map(function (h, i) { return { time: dayOf(h.bar), value: botPct[i] }; }));
    scoreChart.timeScale().fitContent();
    if ($('scoreStatus')) $('scoreStatus').textContent = rows.length + ' days';
  }

  /* ── decision tape ──────────────────────────────────────── */
  function renderTape(decisions) {
    var run = $('tapeRun');
    if (!run || !decisions || !decisions.length) return;

    var cells = decisions.slice().reverse().map(function (d) {
      var act = d.action || 'HOLD';
      var when = String(d.bar || '').slice(0, 10);   // daily bars: the date is the whole label
      var px = +d.price;
      return '<span class="tape__cell">' +
        '<span class="tape__date">' + when + '</span>' +
        '<span class="tape__px">' + (isFinite(px) ? nf2.format(px) : '—') + '</span>' +
        '<span class="tape__act" data-a="' + act + '">' + act + '</span>' +
        '</span>';
    }).join('');

    run.innerHTML = cells + cells;   // duplicated: the marquee loops at -50%
  }

  function loadStatus() {
    fetch(STATUS_API, { cache: 'no-store' })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (d) {
        if (d.bot) renderBot(d.bot);
        renderExecution(d.archive);
        renderTape(d.decisions);
        renderScore(d.history, d.bot);
        if (window.TP && d.trades) window.TP.setTrades(d.trades);
      })
      .catch(function () {
        if ($('stateAge')) $('stateAge').textContent = 'status unreachable';
      });
  }

  /* ── count-up tiles ─────────────────────────────────────── */
  function countUp(el) {
    var target = parseFloat(el.getAttribute('data-count'));
    var dec = parseInt(el.getAttribute('data-dec') || '0', 10);
    if (isNaN(target)) return;
    if (reduced) { el.textContent = target.toFixed(dec); return; }

    var dur = 1100, t0 = null;
    function step(ts) {
      if (t0 === null) t0 = ts;
      var p = Math.min(1, (ts - t0) / dur);
      var eased = 1 - Math.pow(1 - p, 3);
      el.textContent = (target * eased).toFixed(dec);
      if (p < 1) requestAnimationFrame(step);
      else el.textContent = target.toFixed(dec);
    }
    requestAnimationFrame(step);
  }

  function watchCounters() {
    var nodes = document.querySelectorAll('[data-count]');
    if (!('IntersectionObserver' in window)) {
      Array.prototype.forEach.call(nodes, countUp);
      return;
    }
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (!e.isIntersecting) return;
        countUp(e.target);
        io.unobserve(e.target);
      });
    }, { threshold: 0.4 });
    Array.prototype.forEach.call(nodes, function (n) { io.observe(n); });
  }

  /* ── scroll reveals (fallback only) ─────────────────────── */
  function watchReveals() {
    var supported = window.CSS && CSS.supports && CSS.supports('animation-timeline', 'view()');
    var nodes = document.querySelectorAll('.reveal');
    if (reduced || supported) return;
    if (!('IntersectionObserver' in window)) {
      Array.prototype.forEach.call(nodes, function (n) { n.classList.add('in'); });
      return;
    }
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (!e.isIntersecting) return;
        e.target.classList.add('in');
        io.unobserve(e.target);
      });
    }, { rootMargin: '0px 0px -12% 0px', threshold: 0.08 });
    Array.prototype.forEach.call(nodes, function (n) { io.observe(n); });
  }

  /* ── one decode flourish, on the eyebrow only ───────────── */
  function scramble(el) {
    var final = el.textContent;
    var glyphs = '01<>/\\|_-=+*#$%&@';
    var frame = 0, total = final.length * 2 + 12;

    // rAF is frozen in a background tab; leave the real text in place there
    // rather than stranding the reader on a screenful of glyphs.
    if (document.hidden) return;
    document.addEventListener('visibilitychange', function stop() {
      if (!document.hidden) return;
      frame = total + 1;
      el.textContent = final;
      document.removeEventListener('visibilitychange', stop);
    });

    function tick() {
      var out = '', i;
      for (i = 0; i < final.length; i++) {
        var ch = final[i];
        if (ch === ' ') { out += ' '; continue; }
        if (i * 2 < frame) out += ch;
        else out += glyphs[Math.floor(Math.random() * glyphs.length)];
      }
      el.textContent = out;
      frame += 1;
      if (frame <= total) requestAnimationFrame(tick);
      else el.textContent = final;
    }
    tick();
  }

  /* ── boot ───────────────────────────────────────────────── */
  function boot() {
    watchReveals();
    watchCounters();

    var eyebrow = document.querySelector('[data-scramble]');
    if (eyebrow && !reduced) setTimeout(function () { scramble(eyebrow); }, 220);

    loadStatus();
    setInterval(function () { if (!document.hidden) loadStatus(); }, REFRESH_MS);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
