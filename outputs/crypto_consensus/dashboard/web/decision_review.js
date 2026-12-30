// Read-only projection of the latest completed scan. History never supplies a missing vote.
(() => {
  'use strict';
  const panels = new WeakMap();
  const labels = {
    WHALE_TRACKER: 'Smart Money', DEV_WATCHER: 'Dev Check', RUG_GUARD: 'Rug Filter',
    X_SENTIMENT: 'X Sentiment', VOLUME_ANALYST: 'Volume Flow', LIQUIDITY_WARDEN: 'Liq Hunter',
    TG_SCANNER: 'TG Scanner', MIGRATION: 'Migration', POSITION_SIZER: 'Size Calc',
    SNIPER_EXEC: 'Sniper', EXIT_MANAGER: 'Exit Manager', MACRO_CHIEF: 'Risk Gate'
  };
  const mandatory = ['RUG_GUARD', 'MACRO_CHIEF'];
  const walletVotes = ['POSITION_SIZER', 'SNIPER_EXEC', 'EXIT_MANAGER'];
  const market = 'strength-pool-v1';
  const marketLabels = {...labels, DEV_WATCHER:'Holder stability',
    X_SENTIMENT:'Price strength', TG_SCANNER:'Pool stability'};
  const required = [...mandatory, 'DEV_WATCHER', 'MIGRATION', 'LIQUIDITY_WARDEN', ...walletVotes];
  const count = n => Number.isSafeInteger(n) && n >= 0;
  const stamp = t => Number.isFinite(t) && t > 0;
  const fresh = (t, now, limit) => limit > 0 && stamp(t) && t <= now + 5 && now - t <= limit;
  const known = (obj, key) => Object.prototype.hasOwnProperty.call(obj, key);

  function scanIssue(data, now, limit) {
    if (data.connected !== true) return 'Scanner connection unverified.';
    if (data.paper !== false || data.mode !== 'live') return 'No verified live scan.';
    if ((known(data, 'riskVerified') && data.riskVerified !== true) ||
        data.portfolio?.risk_unverified || data.portfolio?.prior_budget)
      return 'Risk profile unverified.';
    if (!['watching', 'scanning'].includes(data.phase)) return 'Waiting for a completed scan.';
    if (!count(data.cycle) || !data.cycle || !stamp(data.at)) return 'Waiting for the first scan.';
    if (!fresh(data.at, now, limit)) return 'Scan stale or timestamp unverified.';
    if (data.roster === market ?
      data.portfolio?.entry_strategy !== market || data.portfolio?.authorized !== true ||
      data.portfolio?.funded !== true || data.portfolio?.connected !== true ||
      !fresh(data.portfolio?.as_of, now, 30) : data.portfolio?.entry_strategy === market)
      return 'Voting strategy unverified.';
    return '';
  }

  function ballot(row, data, now, limit) {
    const rolling = row?.roster === market;
    if (rolling !== (data.roster === market) ||
        (rolling && (!stamp(row.market_at) || row.market_at > row.at))) return null;
    if (row?.source !== 'live' || row.legacy_roles || row.cycle !== data.cycle ||
        !fresh(row.at, now, limit) || row.at > data.at ||
        typeof row.mint !== 'string' || !row.mint.trim() || row.mint.length > 128 || row.entered !== false ||
        !Array.isArray(row.faults) || row.faults.length ||
        !Array.isArray(row.votes) || row.votes.length !== 12 || !Array.isArray(row.vetoes)) return null;
    const votes = new Map();
    let yes = 0;
    for (const v of row.votes) {
      if (typeof v?.agent !== 'string' || !known(labels, v.agent) || votes.has(v.agent) ||
          !['YES', 'NO'].includes(v.vote) || !count(v.confidence) || v.confidence > 100 ||
          typeof v.reason !== 'string' || !v.reason.trim() ||
          v.reason.length > 1024 || Array.from(v.reason).length > 512) return null;
      votes.set(v.agent, v);
      if (v.vote === 'YES') yes++;
    }
    const vetoes = mandatory.filter(name => votes.get(name).vote === 'NO');
    const failed = rolling ? required.filter(name => votes.get(name).vote === 'NO') : [];
    const approved = yes >= 10 && vetoes.length === 0 && failed.length === 0;
    if (row.yes !== yes || row.approved !== approved || vetoes.length !== row.vetoes.length ||
        vetoes.some(name => !row.vetoes.includes(name))) return null;
    // The server emits this path only for a validated ballot from the current roster.
    const path = row.vote_path;
    if (typeof path?.watches_only !== 'boolean' || path.needed !== Math.max(0, 10 - yes) ||
        path.vetoed !== Boolean(vetoes.length)) return null;
    if (rolling) {
      if (!Array.isArray(path.required_no) || path.required_no.length !== failed.length ||
          failed.some(name => !path.required_no.includes(name))) return null;
    } else {
      const social = [votes.get('X_SENTIMENT'), votes.get('TG_SCANNER')];
      const socialYes = social.filter(v => v.vote === 'YES').length;
      const missing = social.filter(v => v.vote === 'NO' && v.confidence === 0 &&
        row[v.agent === 'X_SENTIMENT' ? 'x_coverage' : 'tg_coverage'] === false);
      if (!Array.isArray(path.missing_social) || missing.length !== path.missing_social.length ||
          missing.some(v => !path.missing_social.includes(v.agent)) ||
          path.social_yes !== socialYes || path.other_yes !== yes - socialYes ||
          path.max_with_social !== yes + missing.length) return null;
    }
    const watch = path.watches_only;
    if (!watch && votes.get('POSITION_SIZER').reason.includes('No verified wallet session')) return null;
    if (watch && walletVotes.some(name => votes.get(name).vote === 'YES')) return null;
    return {row, votes, yes, vetoes, approved, watch, rolling, failed};
  }

  // Current wallet access can change independently of the recorded ballot.
  function wallet(data, issue, now) {
    const p = data.portfolio, mode = data.walletMode;
    const current = p && !issue &&
      !['Verify wallet', 'Verify risk', 'Verify budget', 'Verify halt', 'Checking'].includes(mode);
    const recent = current && p.connected === true && fresh(p.as_of, now, 30);
    if (p?.pending === true) return recent ? 'Receipt pending. New entries are blocked.' :
      'Last report · Receipt pending. Wallet unverified.';
    if (!current) return 'Wallet unverified.';
    if (p.authorized === false && !p.armed && !p.protective_stops_active) return 'Watch only · Swaps off.';
    if (p.authorized !== true || !p.wallet || !recent || p.pending !== false) return 'Wallet unverified.';
    if (mode === 'Stops only') return 'Stops only · Entries paused.';
    if (mode === 'Paused' || p.halt_until > 0) return 'Entries paused.';
    if (p.stale?.length) return 'Stale position price · Entries blocked.';
    if (data.armed !== true || p.armed !== true || data.entryStatus === 'Entries waiting')
      return 'Waiting for wallet or entry checks.';
    return 'Final wallet checks still apply.';
  }

  // Use fixed phrases for recognized evidence. Never echo feed text or wallet messages.
  function rugReason(text) {
    const risk = [], unresolved = [];
    if (/mint authority on/i.test(text)) risk.push('mint authority on');
    if (/freeze on/i.test(text)) risk.push('freeze authority on');
    if (/deployer risk observed/i.test(text)) risk.push('creator risk observed');
    if (/contract flagged/i.test(text)) risk.push('contract flagged');
    if (/largest wallet [\d.]+%|top ten hold [\d.]+%/i.test(text)) risk.push('holder concentration over limit');
    if (/LP lock [\d.]+%/i.test(text)) risk.push('LP lock below 99%');
    if (/pool depth \$/i.test(text)) risk.push('pool depth below $25,000');
    if (/pool age [\d.]+ min/i.test(text)) risk.push('pool age below 10 minutes');
    if (/Grok (?:[5-9]|10)\/10\b/i.test(text)) risk.push('Grok risk score above 4/10');
    if (/Grok .*data gaps|Grok review |Grok hourly review/i.test(text))
      unresolved.push('incomplete Grok review');
    if (/missing\/stale audit|audit (?:missing|stale)/i.test(text)) unresolved.push('missing or stale audit');
    if (/no recent attributable sale/i.test(text)) unresolved.push('no verified recent sale');
    if (/stale quote/i.test(text)) unresolved.push('stale quote');
    if (/unknown|unverified|inconsistent/i.test(text)) unresolved.push('unverified token or pool data');
    const parts = [];
    if (risk.length) parts.push('Risk · ' + risk.slice(0, 3).join(', '));
    if (unresolved.length) parts.push('Unresolved · ' + unresolved.slice(0, 2).join(', '));
    return parts.join('. ') || 'Veto reason unverified';
  }

  function migrationRisk(text) {
    if (/not the canonical migration pool/i.test(text)) return 'pool differs from the official migration pool';
    if (/PumpSwap buys or sells paused/i.test(text)) return 'PumpSwap buys or sells paused';
    if (/bonding curve incomplete/i.test(text)) return 'bonding curve incomplete';
    if (/empty LP supply|empty, frozen or inactive/i.test(text)) return 'empty or inactive pool reserves';
    if (/mismatch/i.test(text)) return 'token, pool or quote mismatch';
    return '';
  }

  function gateReason(text) {
    if (/^Equity circuit breaker active/i.test(text)) return 'Account limit · Equity pause active';
    if (/^Portfolio marks or position limit/i.test(text)) return 'Account limit · Position count or stale marks';
    if (/^Order outside current account limits/i.test(text)) return 'Account limit · Order size outside limits';
    if (/^24h BTC /i.test(text)) return 'Risk · BTC or SOL change or volatility outside limits';
    const impact = /^(?:Jupiter estimate · )?Impact (\d{1,3}(?:\.\d{1,12})?)% exceeds the 1% cap on (entry · exit quote skipped|exit)$/.exec(text);
    if (impact && Number(impact[1]) > 1 && Number(impact[1]) <= 100) {
      const side = impact[2] === 'exit' ? 'Sell' : 'Buy';
      return 'Risk · ' + side + ' impact ' + impact[1] + '% exceeds 1%' +
        (side === 'Buy' ? ' · sell quote skipped' : '');
    }
    if (/\bImpact \d+(?:\.\d+)?% exceeds the \d+(?:\.\d+)?% cap\b/i.test(text))
      return 'Risk · Price impact above the cap';
    const path = /^(entry|exit) (unsupported SOL bridge|unsupported intermediate asset|unsupported or inconsistent route preview|no public Jupiter quote \(HTTP 400\))$/.exec(text);
    if (path) {
      const side = path[1] === 'entry' ? 'buy' : 'sell';
      if (path[2] === 'unsupported SOL bridge') return 'Unresolved · Unsupported SOL bridge on the ' + side;
      if (path[2] === 'unsupported intermediate asset') return 'Unresolved · Unexpected token on the ' + side + ' route';
      return 'Unresolved · No verified Jupiter ' + side + ' route';
    }
    if (/\broute misses audited pool\b/i.test(text)) return 'Risk · Route mismatch with the audited pool';
    if (/^Entry and immediate exit could cost over 5%/i.test(text)) return 'Risk · Round trip could cost over 5%';
    const migration = migrationRisk(text);
    if (migration) return 'Risk · ' + migration;
    if (/differs from the quote|quoted size changed|do not belong to one check/i.test(text))
      return 'Risk · Token, pool or quote mismatch';
    if (/BTC\/SOL trend/i.test(text)) return 'Unresolved · Missing or stale BTC and SOL data';
    if (/migration/i.test(text)) return 'Unresolved · Migration check failed';
    if (text === 'Quote deferred · Smart Money, Dev Check and Volume Flow cannot pass')
      return 'Quote deferred · No route was requested. Smart Money, Dev Check and Volume Flow could not pass, leaving at most 9 YES votes';
    if (text === 'Quote deferred · at least three independent checks cannot pass')
      return 'Quote deferred · No route was requested. At least three votes were already unavailable, leaving at most 9 YES votes';
    if (/quote expired/i.test(text)) return 'Unresolved · Expired or missing quote';
    if (/unsupported|quote|route|full sale|price impact|network fee/i.test(text))
      return 'Unresolved · Entry and exit route or cost unverified';
    return 'Veto reason unverified';
  }

  function otherReason(v, rolling) {
    const text = v.reason;
    if (rolling) {
      if (v.agent === 'DEV_WATCHER') {
        if (/^Issuer warning on this token/i.test(text)) return 'issuer warning blocks entry';
        if (/^Earlier contract or authority check failed/i.test(text)) return 'earlier contract or authority check failed';
        return v.confidence === 0 ? 'holder history incomplete or stale' : 'holder concentration increased beyond the limit';
      }
      if (v.agent === 'X_SENTIMENT') return v.confidence === 0 ?
        'three verified prices needed' : 'two rises totaling 1% to 12% required';
      if (v.agent === 'TG_SCANNER') return v.confidence === 0 ?
        'pool history incomplete or stale' : 'adjusted liquidity fell below 95% of the first reading';
    }
    switch (v.agent) {
      case 'DEV_WATCHER':
        if (/^Rug flags/i.test(text)) return 'creator risk observed';
        if (/mint or freeze authority/i.test(text)) return 'authority active or unknown';
        return 'creator history unverified';
      case 'WHALE_TRACKER':
        if (/Large\/tracked buyers \d+ \(need/i.test(text)) return 'fewer than 3 large or tracked buyers';
        if (/Net USD [^·]+\(need/i.test(text)) return 'net buying below $750';
        if (/Largest share [^·]+\(need/i.test(text)) return 'buyer share outside limits';
        return 'accumulation unverified';
      case 'VOLUME_ANALYST':
        if (/^\d+ DEX trades \(need/i.test(text)) return 'fewer than 20 trades';
        if (/^\d wallets \(need 10\+\)/i.test(text)) return 'fewer than 10 wallets';
        if (/^Volume [^·]+\(need/i.test(text)) return 'volume below 1.5× the median';
        if (/^Churn [^·]+\(need/i.test(text)) return 'churn above 25%';
        if (/^(5m DEX|Sample) buys [^·]+\(need/i.test(text)) return 'buy share outside limits';
        return 'volume or trading activity unverified';
      case 'MIGRATION':
        if (/outside PumpSwap coverage/i.test(text)) return 'pool outside PumpSwap coverage';
        return migrationRisk(text) || 'migration unverified';
      case 'TG_SCANNER':
      case 'X_SENTIMENT':
        if (v.confidence === 0) return v.agent === 'X_SENTIMENT' ?
          'no verified X sample · see Checks' : 'no verified Telegram sample · see Checks';
        return /^\d+ independent authors,/i.test(text) ? 'activity or author checks failed' : 'social check failed';
      case 'LIQUIDITY_WARDEN': return 'pool or quote checks failed';
      case 'POSITION_SIZER': return 'size or balance checks failed';
      case 'SNIPER_EXEC': return /^Entry trigger failed/i.test(text) ? 'entry trigger failed' : 'entry checks failed';
      case 'EXIT_MANAGER': return 'exit quote or cost checks failed';
    }
  }

  function reasonsFor(best) {
    const {vetoes, votes, watch, rolling, failed} = best;
    const reasons = vetoes.map(name => {
      const text = votes.get(name).reason;
      const reason = name === 'RUG_GUARD' ? rugReason(text) : gateReason(text);
      return labels[name] + ' veto · ' + reason;
    });
    if (watch) reasons.push('Watch only at review. Size Calc, Sniper and Exit Manager voted NO.');
    const order = rolling ? new Set([...failed, ...votes.keys()]) : votes.keys();
    for (const name of order) {
      const v = votes.get(name);
      if (reasons.length === 4) break;
      if (v.vote === 'NO' && !mandatory.includes(name) && !(watch && walletVotes.includes(name)))
        reasons.push((rolling ? marketLabels : labels)[name] + ' · ' + otherReason(v, rolling));
    }
    return reasons;
  }

  function nextStep(best, anotherPassed) {
    if (best.approved) return 'A ballot cannot confirm a buy. Check wallet history for a finalized fill.';
    if (anotherPassed) return 'A different candidate passed the vote. Check wallet history for a finalized fill.';
    if (best.watch) return 'Watch-only reviews stop at 9/12. Approval needs a new verified wallet review and both risk checks.';
    if (best.rolling && !best.vetoes.length && best.failed.length)
      return 'Entry requires a YES from ' + best.failed.map(name => marketLabels[name]).join(', ') +
        ' and at least 10 YES votes overall.';
    const gap = 10 - best.yes;
    if (gap <= 0) return 'A veto blocks entry even at 10 or more YES votes. Both risk checks must pass.';
    if (gap < best.vetoes.length) return 'Both risk checks must pass, even if the total reaches 10 YES votes.';
    return gap + ' more YES ' + (gap === 1 ? 'vote' : 'votes') +
      ' needed for 10.' + (best.vetoes.length ? ' Both risk checks must pass for approval.' : '');
  }

  const metrics = {
    reviews: 'Reviews', scans: 'Scan cycles with reviews', distinct_mints: 'Distinct mints',
    complete: 'Complete ballots', both_vetoes_passed: 'Both risk checks passed',
    approved: 'Vote approvals', top_yes: 'Highest YES tally',
    smart_money: 'Smart Money YES', volume_flow: 'Volume Flow YES', both_flow: 'Both flow checks YES',
    both_flow_clear: 'Both flow and both risk checks YES',
    dev_check: 'Dev Check YES', telegram: 'TG Scanner YES', roundtrips: 'Two-way quotes checked',
    wallet_sized: 'Size Calc YES with wallet'
  };

  function validSummary(s, at) {
    if (!s || !stamp(s.start) || !stamp(s.end) || s.start > s.end || s.end > at ||
        !count(s.reviews) || s.reviews < 1 || s.reviews > 180 ||
        !count(s.complete) || s.complete > s.reviews || !count(s.top_yes) || s.top_yes > 12 ||
        (!s.complete && s.top_yes) || (s.approved && s.top_yes < 10)) return false;
    for (const key of ['scans', 'distinct_mints'])
      if (!count(s[key]) || s[key] < 1 || s[key] > s.reviews) return false;
    for (const key of ['both_vetoes_passed', 'approved', 'smart_money', 'volume_flow',
                       'both_flow', 'dev_check', 'telegram', 'roundtrips', 'wallet_sized']) {
      if (key === 'wallet_sized' && !known(s, key)) continue;
      if (!count(s[key]) || s[key] > s.complete) return false;
    }
    if (s.reviews > s.scans * s.distinct_mints || (s.top_yes === 12 && !s.approved) ||
        (s.top_yes < 2 && (s.both_flow || s.both_vetoes_passed))) return false;
    if (known(s, 'both_flow_clear') && (!count(s.both_flow_clear) ||
        s.both_flow_clear > Math.min(s.both_flow, s.both_vetoes_passed) ||
        s.both_flow + s.both_vetoes_passed - s.both_flow_clear > s.complete ||
        (s.both_flow_clear && s.top_yes < 4) || (!s.both_flow_clear && s.top_yes === 12))) return false;
    return s.approved <= s.both_vetoes_passed && s.both_flow <= Math.min(s.smart_money, s.volume_flow) &&
      s.smart_money + s.volume_flow - s.both_flow <= s.complete;
  }

  function setText(node, value) {
    if (node.textContent !== value) node.textContent = value;
  }

  function setHidden(node, hidden) {
    if (node.hidden !== hidden) node.hidden = hidden;
  }

  // Mount once. In particular, never replace, focus or toggle the native disclosure on a poll.
  function mount(root) {
    const add = (parent, tag, name, text) => {
      const node = document.createElement(tag);
      if (name) node.className = 'dr-' + name;
      if (text) node.textContent = text;
      parent.appendChild(node);
      return node;
    };
    root.tabIndex = 0;
    root.setAttribute?.('aria-labelledby', 'decisionReviewTitle');
    const head = add(root, 'div', 'head');
    const title = add(head, 'h2', 'title', 'Review status');
    title.id = 'decisionReviewTitle';
    const score = add(head, 'span', 'score');
    const status = add(root, 'p', 'status');
    const candidate = add(root, 'p', 'candidate');
    const checks = add(root, 'div', 'vetoes');
    const badges = mandatory.map(() => add(checks, 'span', 'veto'));
    const list = add(root, 'ul', 'reasons');
    const lines = Array.from({length: 4}, () => add(list, 'li', 'reason'));
    const next = add(root, 'p', 'next');
    const details = add(root, 'details', 'details');
    add(details, 'summary', 'summary', 'Recent reviews');
    const body = add(details, 'div', 'body');
    const note = add(body, 'p', 'note');
    const table = add(body, 'dl', 'metrics');
    const rows = Object.entries(metrics).map(([key, label]) => {
      const row = add(table, 'div', 'metric');
      add(row, 'dt', '', label);
      return {key, row, value: add(row, 'dd')};
    });
    const view = {title, score, status, candidate, badges, list, lines, next, details, note, table, rows};
    panels.set(root, view);
    return view;
  }

  function drawSummary(view, summary) {
    setHidden(view.table, !summary);
    let note = 'No verified review counts for this run.';
    if (summary) {
      const through = new Date(summary.end * 1000).toLocaleString([], {
        month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'
      });
      note = 'This run through ' + through + ' · Up to 180 reviews, including repeats. ' +
        'Vote and quote counts use complete ballots and can overlap. Neither confirms a trade.';
      if (known(summary, 'both_flow_clear')) {
        note += ' Smart Money and Volume Flow both voted YES on ' + summary.both_flow +
          (summary.both_flow === 1 ? ' review.' : ' reviews.');
        if (summary.both_flow) note += ' Of those, ' + summary.both_flow_clear + ' cleared both risk checks.';
      }
    }
    setText(view.note, note);
    for (const {key, row, value} of view.rows) {
      const hidden = !summary || !known(summary, key);
      setHidden(row, hidden);
      let text = hidden ? '' : String(summary[key]);
      if (!hidden && key === 'top_yes') text = summary.complete ? text + '/12' : '—';
      setText(value, text);
    }
  }

  // This list contains rows from one status response only. The overview may
  // show the last completed ballot while a new scan runs, with a timestamp.
  // It must never use individual worker heartbeats to reconstruct a ballot.
  window.pipBoardReviews = function (data) {
    const now = Date.now() / 1000;
    const seconds = known(data,'interval') ? data.interval : 60;
    const limit = Number.isFinite(seconds) && seconds > 0 && seconds < 86400 ? seconds + 65 : -1;
    if (scanIssue(data,now,limit) || data.feed_outages || !Array.isArray(data.scans)) return [];
    const matches = [];
    for (const row of data.scans) {
      const result = ballot(row,data,now,limit);
      if (!result) continue;
      const reasons = result.approved ? [] : reasonsFor(result);
      matches.push({row, reasons, watch:result.watch, failed:result.failed});
    }
    // Every mint must identify one review. A passed ballot is the most
    // relevant outcome even when another token has more YES votes and a veto.
    return matches.filter(({row})=>matches.filter(item=>item.row.mint===row.mint).length===1)
      .sort((a,b)=>Number(b.row.approved)-Number(a.row.approved)
        || b.row.yes-a.row.yes || b.row.at-a.row.at);
  };

  window.pipDecisionReview = function (root, statusData) {
    if (!root || typeof root.appendChild !== 'function') return;
    const view = panels.get(root) || mount(root);
    const data = statusData || {};
    const now = Date.now() / 1000;
    const interval = known(data, 'interval') ? data.interval : 60;
    const limit = Number.isFinite(interval) && interval > 0 && interval < 86400 ? interval + 65 : -1;
    const issue = scanIssue(data, now, limit);
    const scanning = data.phase === 'scanning';
    const scans = Array.isArray(data.scans) ? data.scans : [];
    let best = null, anyPassed = false;
    if (!issue && !scanning && !data.feed_outages) {
      for (const row of scans) {
        const result = ballot(row, data, now, limit);
        if (!result) continue;
        if (result.approved) anyPassed = true;
        if (!best || result.yes > best.yes || (result.yes === best.yes && row.at > best.row.at))
          best = result;
      }
    }
    const walletText = wallet(data, issue, now);
    const waitingForVoters = best && data.votersReady === false;
    let decision, candidate = '', next = '', reasons = [];
    if (best) {
      decision = best.approved ? 'Vote passed.' : best.vetoes.length ? 'Veto blocked entry.' :
        best.failed.length ? 'Required check blocked entry.' : 'Below 10 YES votes.';
      const {symbol, at} = best.row;
      const token = typeof symbol === 'string' && /^\$?[a-zA-Z0-9_-]{1,16}$/.test(symbol) ?
        '$' + symbol.replace(/^\$/, '') : 'Token';
      candidate = token + ' · Highest complete tally this scan' +
        (!waitingForVoters && (now - at > 30 || at > now) ? ' · Recorded vote only' : '');
      if (!best.approved) reasons = reasonsFor(best);
      next = nextStep(best, anyPassed);
    } else {
      decision = issue || (scanning ? 'Scan in progress.' :
        data.feed_outages || !scans.length ? 'No fresh candidates.' :
        'Review incomplete. No verified current ballot.');
      next = data.roster === market ? 'Ten of 12 votes must pass, including all eight required checks.' :
        'Approval requires 10 of 12 YES votes, including Rug Filter and Risk Gate.';
    }
    const warning = issue || scanning ? '' : data.risk_outage ? ' Risk data missing.' :
      data.fault_streak ? ' Vote faults reported.' : '';
    const voterWarning = waitingForVoters ? ' Recorded vote only · Waiting for 12 healthy voters.' : '';
    setText(view.title, best ? (anyPassed ? 'Vote result' : 'Why no trade?') : 'Review status');
    const walletNotice = !anyPassed && walletText === 'Final wallet checks still apply.' ? '' : walletText + ' ';
    setText(view.status, walletNotice + decision + warning + voterWarning);
    setText(view.score, best ? best.yes + '/12 YES' : '—');
    setText(view.candidate, candidate);
    setHidden(view.candidate, !candidate);
    mandatory.forEach((name, i) => {
      const node = view.badges[i], vote = best?.votes.get(name).vote;
      const className = 'dr-veto dr-' + (!vote ? 'unknown' : vote === 'YES' ? 'pass' : 'fail');
      if (node.className !== className) node.className = className;
      setText(node, labels[name] + ' · ' + (vote || 'Unverified'));
    });
    setHidden(view.list, !reasons.length);
    view.lines.forEach((node, i) => {
      setHidden(node, !reasons[i]);
      setText(node, reasons[i] || '');
    });
    setText(view.next, next);
    setHidden(view.details, data.roster === market);
    drawSummary(view, data.roster !== market && !issue && validSummary(data.review_summary, data.at) ? data.review_summary : null);
    setHidden(root, false);
  };
})();
