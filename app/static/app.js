/* Dòng vốn AI · H4B Working Capital V3 — Frontend đồng bộ Backend FastAPI & SQLite */
(() => {
  'use strict';

  const el = (id) => document.getElementById(id);
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));
  const num = (x, digits = 0) => (x == null || x === '' || Number.isNaN(Number(x)))
    ? '—'
    : Number(x).toLocaleString('vi-VN', { maximumFractionDigits: digits });
  const cash = (v) => (v == null || v === '' || Number.isNaN(Number(v))) ? 'Chưa xác định' : `${num(v)} ₫`;
  const pct = (x) => (x == null || x === '' || Number.isNaN(Number(x))) ? '—' : `${num(Number(x) * 100, 2)}%`;
  const sign = (x) => (Number(x) > 0 ? `+${x}` : String(x));
  const day = (t) => (t ? String(t).slice(0, 10).split('-').reverse().join('/') : 'Chưa có');
  const clock = (t) => {
    if (!t) return '—';
    const d = new Date(t);
    return Number.isNaN(d.getTime()) ? String(t) : d.toLocaleString('vi-VN');
  };
  const units = (n) => {
    const val = Number(n || 0);
    return Math.abs(val) >= 1e9 ? `${num(val / 1e9, 2)} tỷ` : `${num(val / 1e6, 1)} tr`;
  };
  const badge = (text, type = '') => `<span class="badge ${type}">${esc(text)}</span>`;
  const kv = (k, v) => `<div class="kv"><span>${esc(k)}</span><b>${esc(v)}</b></div>`;
  const box = (label, value, hint, type = '') =>
    `<article class="metric ${type}"><span>${esc(label)}</span><strong>${esc(value)}</strong><small>${esc(hint)}</small></article>`;
  const optionList = (dict, selected) => Object.entries(dict || {}).map(([k, label]) =>
    `<option value="${esc(k)}" ${k === selected ? 'selected' : ''}>${esc(label)}</option>`
  ).join('');
  const table = (head, rows) =>
    `<div class="tablewrap"><table><thead><tr>${head.map((x) => `<th>${esc(x)}</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div>`;
  const bullet = (items) => `<ul>${(items || []).map((x) => `<li>${esc(x)}</li>`).join('')}</ul>`;

  const CRITERIA = ['Đáp ứng', 'Chi phí', 'Kịp tiến độ', 'Kỳ hạn'];
  const COLLATERAL_LABELS = {
    khong: 'Không yêu cầu',
    cung: 'Tài sản cứng',
    hang_ton: 'Tồn kho hoặc tài sản cứng',
    dat_nong_nghiep: 'Tài sản nông nghiệp',
    tuy_chon: 'Theo điều kiện vay tuần hoàn',
    bat_dong_san: 'Bất động sản',
    may_moc: 'Máy móc thiết bị',
    so_tiet_kiem: 'Sổ tiết kiệm',
    kho_nong_san: 'Kho nông sản',
  };
  const BASIS_DOCS = {
    han_muc_hien_huu: 'Hợp đồng hạn mức đang có và xác nhận hạn mức chưa dùng',
    khoan_phai_thu: 'Hóa đơn bán hàng và xác nhận công nợ của người mua',
    chuoi_cung_ung: 'Xác nhận chương trình tài trợ chuỗi (SCF) và hóa đơn người mua',
    chung_tu_xuat: 'Bộ chứng từ xuất khẩu hợp lệ và xác nhận thanh toán',
    san_tmdt: 'Sao kê đối soát sàn TMĐT và xác nhận doanh thu chờ về',
    don_hang: 'Hợp đồng/đơn hàng đã ký, dự toán chi phí và lịch thu tiền',
    hang_ton_hoac_tsbd: 'Giấy tờ hàng tồn kho hoặc tài sản bảo đảm',
    tsbd_cung: 'Giấy tờ tài sản cứng: bất động sản, máy móc hoặc sổ tiết kiệm',
    nong_san: 'Bằng chứng ngày thu vụ và giấy tờ tài sản nông nghiệp',
    tin_chap: 'Không cần giấy tờ tài sản; dùng hồ sơ chung chứng minh dòng tiền',
    tin_chap_co_dieu_kien: 'Giấy tờ TSBĐ hoặc hàng tồn nếu có; nếu không, hồ sơ chứng minh nhóm CIC 1 và doanh thu từ 20 tỷ',
  };
  const BLOCKER_TEXT = {
    BASELINE_REJECTED: 'Chưa đạt ngưỡng cơ sở (tối thiểu 50 triệu hoặc vượt 1,5 lần kỳ hạn)',
    LATE_DISBURSEMENT_OR_BRIDGE_UNVERIFIED: 'Giải ngân dự kiến trễ hơn ngày chi bắt buộc sau khi cộng ngày tự xoay',
    TENOR_EXCEEDED: 'Thời gian sử dụng vốn vượt 1,5 lần kỳ hạn tối đa của sản phẩm',
    FUNDING_GAP_UNVERIFIED: 'Chưa phủ đủ 100% nhu cầu vốn có đệm, cần chứng minh nguồn bù phần còn thiếu',
    STRUCTURAL_DEFICIT: 'Doanh nghiệp đang thiếu hụt dòng tiền mang tính cơ cấu (lỗ vận hành)',
    NAMED_SOURCE_INSUFFICIENT: 'Nguồn thu có mã và ngày đối soát được chưa đủ gốc, lãi và phí',
    NAMED_SOURCE_MISSING: 'Chưa đối soát được nguồn thu có mã và ngày phù hợp trong kỳ vay',
    POST_FINANCING_NEGATIVE: 'Số dư mô phỏng sau tài trợ vẫn có tuần âm tiền',
    POST_FINANCING_BELOW_BUFFER: 'Số dư sau khi hoàn trả xuống dưới mức đệm an toàn',
    SCHEDULE_OUTSIDE_HORIZON: 'Ngày hoàn trả nằm ngoài phạm vi dự báo 26 tuần',
    REPAYMENT_DATE_MISSING: 'Chưa xác định được ngày thu nguồn trả nợ',
  };
  const TIER_LABEL = {
    A_phu_tu_70: 'Phủ ≥70%',
    B_phu_45_den_70: 'Phủ 45–70%',
    C_phu_duoi_45: 'Phủ <45%',
  };
  const REVIEW_BADGE = {
    cho_rm_duyet: ['Chờ RM duyệt', 'pending'],
    rm_da_duyet: ['RM đã duyệt', 'ok'],
    can_bo_sung_ho_so: ['Cần bổ sung hồ sơ', 'amber'],
    rm_tu_choi: ['RM đã từ chối', 'rejected'],
  };
  const NOTE_TEMPLATES = {
    duyet: 'Đề nghị Quý doanh nghiệp chuẩn bị bản gốc các chứng từ đã kê khai để chuyên viên đối chiếu khi làm việc trực tiếp.',
    bo_sung: 'Đề nghị bổ sung thêm chứng từ nguồn thu trả nợ và sao kê 12 tháng gần nhất, sau đó mở lại phân tích để gửi lại.',
    tu_choi: 'Phương án hiện chưa đáp ứng điều kiện an toàn dòng tiền và nguồn trả nợ đối soát tại thời điểm đánh giá.',
  };

  const state = {
    meta: null,
    token: sessionStorage.getItem('wc_token') || '',
    role: sessionStorage.getItem('wc_role') || '',
    savedSmeToken: sessionStorage.getItem('wc_saved_sme_token') || '',
    authTab: 'sme', // 'sme' | 'register' | 'rm'
    selectedDemo: 'SME0009',
    step: 0, // 0: intake, 1: cashflow, 2: priority, 3: review/result
    panel: 'summary', // 'summary' | 'compare' | 'docs' | 'audit'
    busy: false,
    pollTimer: null,

    // Dữ liệu phiên SME
    smeId: '',
    purpose: 'inventory',
    bundle: null,
    position: null,
    forecast: null, // { summary, weekly_26, triggers, intervals, urgent }
    riskAppetite: null,
    choicePreview: null,
    needOk: false,
    chat: [], // [[userText, botReplyObj], ...]
    review: null, // từ /api/me/review
    snapshot: null, // từ /api/me/ranking
    aiAdvice: null, // từ /api/me/advise
    events: [],
    profileTab: 'profile',

    // Dữ liệu Cổng RM
    rmUser: null,
    rmFilter: '',
    rmQueue: [],
    rmSelectedSme: '',
    rmCase: null, // từ /api/rm/cases/{sme_id}
    rmEdit: null,
    rmAuditTest: null,
    rmSuggestions: [],
    rmChat: [], // [{role, html, rawText, draftNote}]
    rmChatSending: false,

    // Trợ lý số liệu của SME (/api/me/chat): hỏi số liệu, tính thử giả định, lưu quan điểm về khoản vay
    smeChat: freshSmeChat(),
  };

  function freshSmeChat() {
    return { loaded: false, loading: false, busy: false, pending: '', chips: [], messages: [], views: [], error: '' };
  }

  let noticeTimer = null;
  function notice(text) {
    const n = el('notice');
    n.textContent = text;
    n.hidden = false;
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => { n.hidden = true; }, 5500);
  }

  function setAuthSession(token, role) {
    state.smeChat = freshSmeChat();
    state.token = token || '';
    state.role = role || '';
    if (state.token) {
      sessionStorage.setItem('wc_token', state.token);
      sessionStorage.setItem('wc_role', state.role);
    } else {
      sessionStorage.removeItem('wc_token');
      sessionStorage.removeItem('wc_role');
    }
  }

  async function apiFetch(path, options = {}, customToken = null) {
    const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
    const tok = customToken !== null ? customToken : state.token;
    if (tok) headers.Authorization = `Bearer ${tok}`;
    const res = await fetch(path, { ...options, headers });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || data.message || `Lỗi kết nối (${res.status})`);
    }
    return data;
  }

  async function runTask(fn) {
    if (state.busy) return;
    state.busy = true;
    const root = el('root');
    root.setAttribute('aria-busy', 'true');
    el('notice').hidden = true;
    try {
      await fn();
    } catch (err) {
      notice(err.message || String(err));
    } finally {
      state.busy = false;
      root.removeAttribute('aria-busy');
    }
  }

  function stopPolling() {
    if (state.pollTimer) clearInterval(state.pollTimer);
    state.pollTimer = null;
  }

  function startReviewPolling() {
    stopPolling();
    if (state.role !== 'sme' || state.step !== 3) return;
    if (!state.review || state.review.status !== 'cho_rm_duyet') return;
    state.pollTimer = setInterval(async () => {
      try {
        const r = await apiFetch('/api/me/review');
        if (!state.review || r.status !== state.review.status || r.decided_at !== state.review.decided_at) {
          state.review = r;
          await fetchSmeSnapshotQuiet();
          render();
          if (r.status !== 'cho_rm_duyet') {
            stopPolling();
            notice('Chuyên viên RM vừa cập nhật kết quả rà soát hồ sơ!');
          }
        }
      } catch { /* bỏ qua lỗi mạng tạm thời */ }
    }, 5000);
  }

  async function fetchSmeSnapshotQuiet() {
    try {
      state.snapshot = await apiFetch('/api/me/ranking');
    } catch {
      state.snapshot = null;
    }
  }

  function humanBlockers(rawStr) {
    return String(rawStr || '')
      .split('|')
      .filter(Boolean)
      .map((code) => BLOCKER_TEXT[code] || code);
  }

  function allocationArr(ra) {
    const w = (ra && ra.weights_pp) || { dap_ung: 34, chi_phi: 36, kip_tien_do: 16, ky_han: 14 };
    return [w.dap_ung, w.chi_phi, w.kip_tien_do, w.ky_han];
  }

  function rateSourceText(o) {
    if (o.nguon_tai_san === 'han_muc_hien_huu') return 'Dùng lãi suất và hạn mức chưa dùng hiện hữu của hồ sơ.';
    if (o.co_so_lai_suat === 'cong_khai') {
      return 'Lãi suất tham chiếu công khai theo tháng (quy đổi năm để so sánh trên cùng mặt bằng).';
    }
    if (o.co_so_lai_suat === 'mot_phan_cong_khai') {
      return 'Trần hạn mức có tham chiếu công khai; lãi suất và phí theo khung danh mục sản phẩm.';
    }
    return 'Lãi suất và phí ước tính theo khung danh mục sản phẩm giả lập.';
  }

  function sourceItemLabel(s) {
    const names = { order: 'Đơn hàng', invoice: 'Hóa đơn', market: 'Sàn TMĐT', harvest: 'Thu vụ ước tính' };
    return `${names[s.kind] || 'Nguồn thu'} · ${s.id} · ${day(s.day)}`;
  }

  function parseOfferSources(o) {
    if (Array.isArray(o.repayment_sources_detail) && o.repayment_sources_detail.length) {
      return o.repayment_sources_detail;
    }
    const raw = String(o.repayment_sources || '').trim();
    if (!raw) return [];
    return raw.split('|').filter(Boolean).map((item) => {
      const [left, amt] = item.split(':');
      const [id, dt] = (left || '').split('@');
      const kind = String(id).startsWith('DH-') ? 'order' : String(id).startsWith('vu_mua') ? 'harvest' : 'invoice';
      return { id, day: dt, amount: Number(amt || 0), kind };
    });
  }

  // ==================== COMPONENTS DÙNG CHUNG ====================

  function tracker(active) {
    return `<nav aria-label="Tiến độ">${['Hồ sơ', 'Dòng tiền', 'Trọng số', 'Duyệt & tư vấn'].map((x, i) =>
      `<div class="stage ${i < active ? 'done' : i === active ? 'active' : ''}" ${i === active ? 'aria-current="step"' : ''}>
        <span>${i < active ? '✓' : i + 1}</span>${x}</div>`
    ).join('')}</nav>`;
  }

  function traceHtml(events, smeId) {
    if (!events || !events.length) return '';
    return `<details class="detail"><summary>Nhật ký phiên và đồng ý (${events.length} sự kiện)</summary>
      ${events.map((e) => kv(`Bản ${e.version} · ${clock(e.at)}`, e.event)).join('')}
      <p class="muted">Sự đồng ý áp dụng cho dữ liệu hồ sơ và ủy quyền tra cứu CIC của ${esc(smeId)} trong phiên tư vấn.</p>
    </details>`;
  }

  function pageHead(title, smeId, scope, industry, purposeKey, stepIdx) {
    const purposes = (state.meta && state.meta.purposes) || {};
    return `<div class="pagehead">
      <div>
        <div class="row case">
          <strong>${esc(smeId)}</strong>
          ${badge(scope === 'chi_vpbank' ? 'Chỉ VPBank' : 'Thị trường')}
        </div>
        <h1>${esc(title)}</h1>
        <p>${esc(industry || 'Doanh nghiệp SME')} · ${esc(purposes[purposeKey] || 'Bổ sung vốn lưu động')}</p>
      </div>
      ${tracker(stepIdx)}
    </div>`;
  }

  // ==================== BƯỚC 0: INTAKE & ĐĂNG NHẬP ====================

  function renderIntake() {
    const purposes = (state.meta && state.meta.purposes) || {};
    const demos = ((state.meta && state.meta.demo_accounts) || []).filter((d) => d.featured);
    const rmDemos = (state.meta && state.meta.rm_demo_accounts) || [];
    const curDemo = demos.find((d) => d.sme_id === state.selectedDemo) || demos[0] || { sme_id: 'SME0009', default_purpose: 'inventory' };

    let formBody = '';
    if (state.authTab === 'sme') {
      formBody = `
        <form id="intake-sme-form">
          <div class="grid2">
            <div>
              <label for="key">Mã doanh nghiệp / Tài khoản</label>
              <input id="key" name="key" value="${esc(state.selectedDemo)}" maxlength="40" autocomplete="off" spellcheck="false" required>
            </div>
            <div>
              <label for="login-pw">Mật khẩu</label>
              <input id="login-pw" type="password" value="demo123" required>
            </div>
          </div>
          <small>Chọn nhanh một trong 8 hồ sơ mẫu ở khung bên phải (mật khẩu mặc định: <code>demo123</code>).</small>
          <label for="purpose">Mục đích sử dụng vốn</label>
          <select id="purpose">${optionList(purposes, state.purpose || curDemo.default_purpose)}</select>
          <div class="consent">
            <label class="tick"><input type="checkbox" id="dataOK" checked required><span>Tôi đồng ý chia sẻ dữ liệu tài chính của hồ sơ để hệ thống phân tích và tư vấn trong phiên này.</span></label>
            <label class="tick"><input type="checkbox" id="cicOK" checked required><span>Tôi đồng ý ủy quyền tra cứu thông tin tín dụng CIC để sàng lọc điều kiện sản phẩm.</span></label>
          </div>
          <button class="btn primary wide" type="submit">Phân tích dòng tiền <span>→</span></button>
        </form>`;
    } else if (state.authTab === 'register') {
      const loaiHinhOpts = ((state.meta && state.meta.loai_hinh_options) || []).map((x) => `<option value="${esc(x)}">${esc(x)}</option>`).join('');
      const sectorOpts = ((state.meta && state.meta.sectors) || []).map((s) => `<option value="${esc(s.value)}">${esc(s.label)}</option>`).join('');
      formBody = `
        <form id="intake-register-form">
          <div class="grid2">
            <div>
              <label for="reg-user">Tên đăng nhập *</label>
              <input id="reg-user" placeholder="Tối thiểu 3 ký tự" required>
            </div>
            <div>
              <label for="reg-pw">Mật khẩu *</label>
              <input id="reg-pw" type="password" placeholder="Tối thiểu 4 ký tự" required>
            </div>
          </div>
          <label for="reg-name">Tên doanh nghiệp *</label>
          <input id="reg-name" placeholder="Ví dụ: Công ty TNHH Sản xuất Minh Phát" required>
          <div class="grid2">
            <div>
              <label for="reg-type">Loại hình</label>
              <select id="reg-type"><option value="">-- Chọn loại hình --</option>${loaiHinhOpts}</select>
            </div>
            <div>
              <label for="reg-sector">Ngành nghề</label>
              <select id="reg-sector"><option value="">-- Chọn ngành --</option>${sectorOpts}</select>
            </div>
          </div>
          <button class="btn primary wide" type="submit">Tạo tài khoản &amp; Nhập hồ sơ <span>→</span></button>
        </form>`;
    } else {
      formBody = `
        <form id="intake-rm-form">
          <p class="muted">Dành cho chuyên viên quan hệ khách hàng (RM) rà soát các phương án doanh nghiệp đã gửi, chạy chấm chéo và trao đổi với Chatbot nghiệp vụ.</p>
          <div class="grid2">
            <div>
              <label for="rm-user">Tài khoản RM</label>
              <input id="rm-user" value="${esc((rmDemos[0] && rmDemos[0].username) || 'rm01')}" required>
            </div>
            <div>
              <label for="rm-pw">Mật khẩu</label>
              <input id="rm-pw" type="password" value="demo123" required>
            </div>
          </div>
          <div class="chips" style="margin-top:12px">
            ${rmDemos.map((r) => `<button type="button" class="chip" data-rmdemo="${esc(r.username)}">${esc(r.username)} · ${esc(r.ho_ten)}</button>`).join('')}
          </div>
          <button class="btn primary wide" type="submit">Mở Cổng Chuyên viên RM <span>→</span></button>
        </form>`;
    }

    return `
      <section class="hero">
        <div class="kicker"><i></i> H4B WORKING CAPITAL &nbsp;·&nbsp; MULTI-AGENT INTELLIGENCE</div>
        <h1>Dòng vốn thông minh.<br><em>Quyết định vững vàng.</em></h1>
        <p>Hệ thống đa tác nhân AI &amp; Engine tất định hỗ trợ doanh nghiệp nhận diện thiếu hụt dòng tiền 26 tuần, tìm phương án tài trợ phù hợp và kiểm tra chéo trước khi chuyên viên RM tư vấn.</p>
        <div class="row">
          <a class="btn primary" href="#workspace">Trải nghiệm ngay <span>↗</span></a>
          <a class="btn linebtn" href="#agents">Khám phá hệ thống AI</a>
        </div>
        <div class="herofoot"><span><b>4</b> Vai trò chấm chéo</span><span><b>26</b> tuần dự báo</span><span><b>25</b> sản phẩm tài trợ</span></div>
      </section>

      <div class="sectionlabel" id="agents"><b>Hệ thống đa tác nhân</b><span>Điều phối Engine tất định · kiểm tra chéo 4 vai trò · RM xác nhận</span></div>
      <div class="agentflow">
        <div class="agentcard"><span class="dot"></span><div class="agenticon">↗</div><b>Cashflow Analyst</b><small>Dự báo 26 tuần &amp; phát hiện thiếu vốn</small></div>
        <div class="agentcard"><span class="dot"></span><div class="agenticon">✧</div><b>AI Advisor</b><small>Nhận diện khẩu vị &amp; giải thích phương án</small></div>
        <div class="agentcard"><span class="dot"></span><div class="agenticon">≋</div><b>Financing Agent</b><small>Sàng lọc R01–R10 &amp; xếp hạng gói vay</small></div>
        <div class="agentcard"><span class="dot"></span><div class="agenticon">✓</div><b>Risk Agent</b><small>Đối soát nguồn trả, stress &amp; chấm chéo</small></div>
      </div>

      <div id="workspace" class="pagehead">
        <div>
          <p class="eyebrow">Tư vấn tài chính doanh nghiệp</p>
          <h1>Phương án vốn lưu động</h1>
          <p>Kiểm tra thời điểm thiếu tiền, chi phí tài trợ và khả năng trả nợ trực tiếp từ cơ sở dữ liệu SQLite.</p>
        </div>
        ${tracker(0)}
      </div>

      <div class="startgrid">
        <div class="card intro">
          <div class="line"><h2>Mở hồ sơ tư vấn</h2>${badge('SQLite · Engine V3')}</div>
          <div class="authswitch" role="tablist">
            <button type="button" data-authtab="sme" aria-pressed="${state.authTab === 'sme'}">Doanh nghiệp (SME)</button>
            <button type="button" data-authtab="register" aria-pressed="${state.authTab === 'register'}">Đăng ký mới</button>
            <button type="button" data-authtab="rm" aria-pressed="${state.authTab === 'rm'}">Chuyên viên (RM)</button>
          </div>
          ${formBody}
        </div>

        <aside class="dark samples">
          <div class="line"><p class="eyebrow">Bộ tình huống tiêu biểu</p><span class="sampleicon" aria-hidden="true">↗</span></div>
          <h2>Chọn hồ sơ mẫu</h2>
          <p>Chọn nhanh một doanh nghiệp trong 1.350 hồ sơ của kho dữ liệu để trải nghiệm trọn vẹn luồng phân tích.</p>
          <div class="samplelist">
            ${demos.map((d) => `
              <button class="sample" type="button" data-demo="${esc(d.sme_id)}" data-purpose="${esc(d.default_purpose)}" aria-pressed="${state.selectedDemo === d.sme_id && state.authTab === 'sme'}">
                <span>${esc(d.sme_id)}</span>
                <strong>${esc(d.label)}${d.req ? `<em class="req">${esc(d.req)}</em>` : ''}</strong>
                <small>${esc(d.scope_tag)}</small>
                <b>↗</b>
              </button>
            `).join('')}
          </div>
          <div class="samplefacts">
            <div><b>1.350</b>hồ sơ SME</div>
            <div><b>26</b>tuần dự báo</div>
            <div><b>25</b>sản phẩm</div>
          </div>
        </aside>
      </div>`;
  }

  // ==================== BƯỚC 1: DÒNG TIỀN 26 TUẦN ====================

  function weekInfoHtml(weeks, idx) {
    const w = weeks[idx] || weeks[0];
    if (!w) return '';
    const bal = Number(w.so_du_cuoi_vnd);
    return `<b>Tuần ${w.tuan} · ${day(w.ngay_ket_thuc)}</b>
      <span>Thu ${cash(w.thu_ky_vong_vnd)}</span>
      <span>Chi ${cash(w.chi_ky_vong_vnd)}</span>
      <strong class="${bal < 0 ? 'negative' : ''}">${cash(bal)}</strong>`;
  }

  function renderChart(summary, weeks) {
    const values = weeks.map((x) => Number(x.so_du_cuoi_vnd));
    const buf = Number(summary.muc_an_toan_btc_vnd || 0);
    const bottomWk = Number(summary.tuan_so_du_thap_nhat || 1);
    const min = Math.min(0, ...values);
    const max = Math.max(buf, ...values);
    const range = Math.max(1, max - min);
    const X = (i) => 74 + i * 26.6;
    const Y = (n) => 20 + 204 * (max - n) / range;
    const line = values.map((b, i) => `${X(i)},${Y(b)}`).join(' ');
    const ticks = [max, (max + min) * 0.5, min].filter((b, i) => i !== 1 || Math.abs(b) > range * 0.1);
    if (max > 0 && min < 0 && Math.min(max, -min) > range * 0.1) ticks.push(0);

    return `<div class="line charthead"><h2>Số dư cuối tuần</h2><div class="row legend"><i></i> Số dư <i></i> Mức đệm</div></div>
      <div class="plot">
        <svg viewBox="0 0 765 265" role="img" aria-label="Số dư 26 tuần, thấp nhất tuần ${bottomWk}">
          <defs><linearGradient id="fade" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stop-color="#00B74F" stop-opacity=".18"/>
            <stop offset="100%" stop-color="#00B74F" stop-opacity=".02"/>
          </linearGradient></defs>
          ${ticks.map((n) => `<line x1="74" y1="${Y(n)}" x2="739" y2="${Y(n)}" stroke="${n ? '#dce5dc' : '#a1b4a3'}"/>
            <text x="65" y="${Y(n) + 4}" text-anchor="end">${n ? units(n) : '0'}</text>`).join('')}
          <polygon fill="url(#fade)" points="74,${Y(0)} ${line} 739,${Y(0)}"/>
          <line x1="74" y1="${Y(buf)}" x2="739" y2="${Y(buf)}" stroke="#E00500" stroke-width="1.6" stroke-dasharray="6 5"/>
          <polyline fill="none" stroke="#009A43" stroke-width="3" stroke-linejoin="round" points="${line}"/>
          ${values.map((n, i) => `<g data-week="${i}" tabindex="0" aria-label="Tuần ${i + 1}, ${cash(n)}">
            <circle cx="${X(i)}" cy="${Y(n)}" r="${i === bottomWk - 1 ? 6 : 3.5}" stroke="white" stroke-width="1.4" fill="${n < 0 ? '#E00500' : '#009A43'}"/>
            <rect x="${X(i) - 12}" y="6" width="25" height="225" fill="transparent"/>
            ${i % 3 === 0 || i === 25 ? `<text text-anchor="middle" x="${X(i)}" y="250">T${i + 1}</text>` : ''}
          </g>`).join('')}
        </svg>
      </div>
      <div class="chartweek" id="weekinfo">${weekInfoHtml(weeks, Math.max(0, bottomWk - 1))}</div>
      <details class="detail"><summary>Xem bảng 26 tuần</summary>
        ${table(
          ['Tuần', 'Ngày cuối', 'Đầu kỳ', 'Thu', 'Chi', 'Cuối kỳ'],
          weeks.map((w) => `<tr><td>${w.tuan}</td><td>${day(w.ngay_ket_thuc)}</td><td>${num(w.so_du_dau_vnd)}</td><td>${num(w.thu_ky_vong_vnd)}</td><td>${num(w.chi_ky_vong_vnd)}</td><td class="${Number(w.so_du_cuoi_vnd) < 0 ? 'negative' : ''}">${num(w.so_du_cuoi_vnd)}</td></tr>`).join('')
        )}
        <small>Đơn vị: đồng (VND). Số dư cuối tuần = Số dư đầu tuần + Thu kỳ vọng − Chi kỳ vọng.</small>
      </details>`;
  }

  function renderOverview() {
    const tables = (state.bundle && state.bundle.tables) || {};
    const prof = tables.sme_profile || {};
    const fin = tables.financial_assessment || {};
    const cred = tables.credit_collateral || {};
    const audit = (state.bundle && state.bundle.profile_audit) || { completeness_pct: 0, missing_critical_items: [], weakness_and_warning_items: [] };
    const headHtml = pageHead('Dòng tiền 26 tuần', state.smeId, fin.pham_vi_tu_van, prof.nganh || prof.ten_doanh_nghiep, state.purpose, 1);

    if (!state.forecast || !state.forecast.summary) {
      return `${headHtml}
        <section class="card">
          <div class="line">
            <h2>Hồ sơ chưa đủ dữ liệu để dự báo dòng tiền 26 tuần</h2>
            ${badge(`Hoàn thiện ${audit.completeness_pct || 0}%`, 'amber')}
          </div>
          <p>Doanh nghiệp cần cập nhật các mục thông tin còn thiếu dưới đây để hệ thống tính toán đáy dòng tiền, mức đệm an toàn và sàng lọc sản phẩm vay:</p>
          ${bullet((audit.missing_critical_items || []).map((m) => `${m.label}: ${m.impact}`))}
          <div class="row" style="margin-top:18px">
            <button type="button" class="btn primary" data-act="open-profile-modal">Cập nhật dữ liệu hồ sơ ngay →</button>
          </div>
        </section>
        ${traceHtml(state.events, state.smeId)}`;
    }

    const s = state.forecast.summary;
    const weeks = state.forecast.weekly_26 || [];
    const intervals = state.forecast.intervals || [];
    const triggers = state.forecast.triggers || [];
    const urgent = Boolean(state.forecast.urgent);
    const pos = state.position || { receivable: 0, overdue_ar: 0, payable: 0, next_due: '' };
    const period = intervals.map(([x, y]) => (x === y ? `T${x}` : `T${x}–${y}`)).join(', ');
    const deficit = Number(s.tham_hut_thuc_te_vnd || 0);
    const purposes = (state.meta && state.meta.purposes) || {};

    return `${headHtml}
      <div class="metrics">
        ${box('Thiếu hụt thực tế', cash(deficit), s.tuan_am_dau_tien ? `${period} · ${s.so_tuan_am} tuần âm` : 'Không có tuần âm', deficit ? 'warn' : '')}
        ${box('Mức đệm an toàn', cash(s.muc_an_toan_btc_vnd), '14/30 chi phí tháng, tối thiểu 30 triệu')}
        ${box('Nhu cầu có đệm', cash(s.nhu_cau_von_btc_vnd), `13 tuần đầu · ${cash(s.nhu_cau_von_btc_13t_vnd)}`, 'tint')}
      </div>

      <div class="gridmain">
        <div class="stack">
          <section class="card">${renderChart(s, weeks)}</section>
          <section class="card">
            <h2>Điểm cần lưu ý</h2>
            ${bullet(triggers.length ? triggers : ['Dự báo không phát sinh cảnh báo thiếu tiền.'])}
            <details class="detail"><summary>Căn cứ tính nhu cầu</summary>
              ${kv('Tiền khả dụng đầu kỳ', cash(s.tien_kha_dung_dau_ky_vnd))}
              ${kv(`Đáy tuần ${s.tuan_so_du_thap_nhat}`, cash(s.so_du_thap_nhat_vnd))}
              ${kv('Tuần đầu dưới đệm', s.tuan_thung_muc_an_toan_dau_tien || 'Không có')}
              ${kv('Hồi phục về đệm sau đáy', day(s.ngay_phuc_hoi_muc_an_toan))}
              <p>Từ tiền khả dụng đầu kỳ, cộng thu và trừ chi kỳ vọng từng tuần. Không cộng trùng hóa đơn phải thu mở hoặc hạn mức chưa dùng vào số dư. Nhu cầu vốn bằng phần dương của (Mức đệm − Đáy dòng tiền), làm tròn lên triệu đồng.</p>
            </details>
          </section>
        </div>

        <div class="stack">
          <section class="card">
            <div class="line">
              <h2>Khả năng xoay vốn</h2>
              ${badge(urgent ? 'Khẩn cấp' : 'Bình thường', urgent ? 'amber' : '')}
            </div>
            ${kv('Ngày chi bắt buộc', day(fin.ngay_chi_trong_yeu))}
            ${kv('Tự xoay vốn', `${fin.so_ngay_co_the_tu_xoay ?? 0} ngày`)}
            ${kv('Tiền đầu kỳ', cash(fin.tien_kha_dung_vnd))}
            ${kv('Hạn mức còn trống', cash(cred.han_muc_chua_dung_vnd))}
            <button type="button" class="btn primary wide" data-act="go-weights">Thiết lập trọng số <span>→</span></button>
            <details class="detail"><summary>Đổi mục đích sử dụng vốn</summary>
              <form id="purpose-form">
                <label for="ov-purpose">Mục đích sử dụng vốn</label>
                <select id="ov-purpose">${optionList(purposes, state.purpose)}</select>
                <div class="row" style="margin-top:12px">
                  <button class="btn primary small" type="submit">Lưu mục đích</button>
                  <button class="btn linebtn small" type="button" data-act="open-profile-modal">Chỉnh sửa dữ liệu hồ sơ</button>
                </div>
              </form>
            </details>
          </section>

          <section class="card">
            <h2>Hồ sơ tài chính</h2>
            ${kv('Doanh nghiệp', prof.ten_doanh_nghiep || state.smeId)}
            ${kv('Phải thu còn lại', cash(pos.receivable))}
            ${kv('Trong đó quá hạn', cash(pos.overdue_ar))}
            ${kv('Phải trả còn lại', cash(pos.payable))}
            ${pos.next_due ? kv('Hạn trả NCC gần nhất', day(pos.next_due)) : ''}
            ${kv('Chi phí vận hành/tháng', cash(fin.chi_phi_van_hanh_thang_vnd))}
            ${kv('Biên gộp / Tỷ lệ chi phí', `${pct(fin.loi_nhuan_gop_pct)} / ${pct(fin.chi_phi_van_hanh_tren_doanh_thu)}`)}
            ${kv('Dư nợ hiện hữu', cash(cred.du_no_hien_huu_vnd))}
            <details class="detail"><summary>Hồ sơ pháp lý, tín dụng và CIC</summary>
              ${kv('Loại hình', prof.loai_hinh || '—')}
              ${kv('Thời gian hoạt động', `${prof.so_thang_hoat_dong ?? '—'} tháng`)}
              ${kv('Doanh thu 12 tháng', cash(fin.doanh_thu_12_thang_vnd))}
              ${kv('Ngân hàng chính', cred.ngan_hang_chinh || '—')}
              ${kv('Tổng hạn mức', cash(cred.han_muc_tong_vnd))}
              ${kv('Lãi suất hạn mức', pct(cred.lai_suat_han_muc_hien_huu))}
              ${kv('Nhóm nợ CIC', cred.nhom_no_cic ?? '—')}
              ${kv('Nợ quá hạn', Number(cred.no_qua_han) ? 'Có' : 'Không')}
              ${kv('Tài sản bảo đảm', Number(cred.gia_tri_tsbd_vnd) > 0 ? (COLLATERAL_LABELS[cred.loai_tsbd] || cred.loai_tsbd) : 'Không có')}
              ${kv('Giá trị bảo đảm', cash(cred.gia_tri_tsbd_vnd))}
              ${kv('Công nợ xác nhận làm nguồn', cash(cred.cong_no_xac_nhan_vnd))}
            </details>
          </section>
        </div>
      </div>
      ${traceHtml(state.events, state.smeId)}`;
  }

  // ==================== BƯỚC 2: TRỌNG SỐ & TRỢ LÝ CHAT ====================

  function recapText() {
    const s = state.forecast && state.forecast.summary;
    const fin = (state.bundle && state.bundle.tables && state.bundle.tables.financial_assessment) || {};
    const purposes = (state.meta && state.meta.purposes) || {};
    const pText = (purposes[state.purpose] || 'bổ sung vốn lưu động').replace(/ hoặc nguyên liệu$/, '');
    if (!s || !Number(s.nhu_cau_von_btc_vnd)) {
      return 'Dạ trước khi mình đi vào chọn phương án, em xin phép điểm lại nhanh bài toán của bên mình nhé: dự báo 26 tuần chưa thấy tuần nào thiếu tiền hay xuống dưới mức đệm an toàn. Thông tin này đã khớp với kế hoạch của Anh/Chị chưa ạ?';
    }
    const need = Number(s.nhu_cau_von_btc_vnd);
    const amt = need >= 1e9 ? `${num(need / 1e9, 2)} tỷ đồng` : `${num(need / 1e6, 0)} triệu đồng`;
    const when = fin.ngay_chi_trong_yeu ? `ngày ${day(fin.ngay_chi_trong_yeu)}` : `tuần ${s.tuan_am_dau_tien || s.tuan_thung_muc_an_toan_dau_tien || 1} của dự báo`;
    return `Dạ trước khi mình đi vào chọn phương án, em xin phép điểm lại nhanh bài toán của bên mình nhé: mình đang cần thu xếp khoảng ${amt} để ${pText.charAt(0).toLowerCase() + pText.slice(1)}, và cần có vốn trước ${when}. Thông tin này đã khớp với kế hoạch của Anh/Chị chưa ạ?`;
  }

  function normVi(t) {
    return String(t || '').toLowerCase().replace(/đ/g, 'd').normalize('NFD').replace(/[\u0300-\u036f]/g, '').match(/[a-z0-9]+/g)?.join(' ') || '';
  }

  function tryLocalChatAnswer(q) {
    const r = normVi(q);
    if (!state.needOk && /^(chua|khong) (dung|khop)|^sai\b/.test(r)) {
      return 'Dạ vâng. Mục đích vay hoặc số liệu dòng tiền Anh/Chị có thể xem và cập nhật lại ở bước Dòng tiền (bấm nút "← Xem dòng tiền" bên dưới) rồi quay lại đây giúp em ạ.';
    }
    if (!state.needOk && /^(dung|dung roi|chinh xac|khop|da khop|vang|ok)\b/.test(r)) {
      state.needOk = true;
      apiFetch('/api/me/session-event', {
        method: 'POST',
        body: JSON.stringify({ event: 'Doanh nghiệp xác nhận mục đích và nhu cầu vốn', bump_version: false }),
      }).then((res) => { if (res.events) state.events = res.events; }).catch(() => {});
      return 'Dạ em cảm ơn Anh/Chị. Khi chọn phương án, Anh/Chị ưu tiên chi phí thấp hơn hay nhận tiền nhanh hơn ạ? Anh/Chị nhắn ở đây hoặc kéo thanh Rẻ hơn ↔ Nhanh hơn bên phải đều được.';
    }
    if (/\b(thu no|doi no|gian no|truoc khi vay|khong vay)\b/.test(r)) {
      const pos = state.position || {};
      const items = [];
      if (pos.overdue_ar > 0) items.push(`thu hồi ${units(pos.overdue_ar)} công nợ phải thu đã quá hạn`);
      if (pos.earliest_ar_id) items.push(`đề nghị khách hàng thanh toán sớm hóa đơn ${pos.earliest_ar_id} (dự kiến về ${day(pos.earliest_ar_day)})`);
      if (pos.next_due) items.push(`thương lượng giãn khoản phải trả nhà cung cấp hạn ${day(pos.next_due)}`);
      if (!items.length) items.push('rà soát thu công nợ sớm hoặc bổ sung vốn chủ sở hữu');
      return `Trước khi vay mới có thể thử: ${items.join('; ')}. Lưu ý: các khoản này cần đối tác xác nhận nên hệ thống chưa tự động trừ khỏi nhu cầu vốn dự báo.`;
    }
    return null;
  }

  function renderChoicePreviewBox(cp, delta) {
    if (!cp || !cp.pool_count) {
      return '<p class="note">Hồ sơ cần chuyên viên xem xét kỹ điều kiện sàng lọc hoặc dòng tiền. Chi tiết kết quả sẽ hiển thị ở bước tiếp theo.</p>';
    }
    const effect = delta < 0
      ? 'Hệ thống sẽ coi trọng chi phí thấp hơn khi xếp hạng.'
      : delta > 0
        ? 'Hệ thống sẽ coi trọng tốc độ giải ngân kịp hạn hơn khi xếp hạng.'
        : 'Hệ thống cân bằng giữa chi phí và tốc độ nhận tiền theo mặc định.';
    return `<div class="checks">
        <div>${cp.tier_a_count ? 'Kênh đủ điều kiện, phủ từ 70% nhu cầu' : 'Kênh đủ điều kiện hồ sơ'} <b>${cp.pool_count}${cp.tier_a_count && cp.eligible_count > cp.tier_a_count ? ` / ${cp.eligible_count}` : ''}</b></div>
        <div>Kịp hạn chi <b>${cp.on_time_count}/${cp.pool_count} kênh</b></div>
        <div>Thời gian giải ngân <b>${cp.lead_min_days}–${cp.lead_max_days} ngày</b></div>
        <div>Lãi và phí ước tính <b>${units(cp.cost_min_vnd)}–${units(cp.cost_max_vnd)}</b></div>
      </div>
      <p class="hint">${effect} Hồ sơ chung hiện thiếu ${cp.missing_docs_count}/${cp.total_docs_count} giấy tờ. Xác nhận mức ưu tiên để hệ thống xếp hạng, chạy chấm chéo và gửi chuyên viên RM.</p>`;
  }

  // ---------- Trợ lý số liệu cho SME ----------
  function renderSmeAssistant() {
    const c = state.smeChat;
    const msgs = c.messages.map((m) => (m.role === 'user'
      ? `<div class="mine">${esc(m.text)}</div>`
      : `<div class="bot">${m.rewritten ? `<small>Mình hiểu câu này là: <i>${esc(m.rewritten)}</i></small>` : ''}${m.intent ? `<small>Mình hiểu bạn đang hỏi về: <b>${esc(m.intent.nhan)}</b>${m.intent.nguon === 'ai' ? ' (AI nhận diện)' : ''}</small>` : ''}${formatRmChatMarkdown(m.text)}${m.note ? `<small>${esc(m.note)}</small>` : ''}</div>`)).join('');
    const body = c.error
      ? `<div class="bot">${esc(c.error)}</div>`
      : (c.loaded ? msgs : '<div class="bot">Đang tải trợ lý…</div>');
    const views = (c.views || []).map((v) => kv(v.nhan, v.gia_tri)).join('');
    return `<section class="card" id="sme-assist">
      <p class="eyebrow">Trợ lý số liệu</p>
      <h2>Hỏi số liệu, thử giả định, nêu quan điểm</h2>
      <p class="muted">Ví dụ: <i>“Đáy dòng tiền là bao nhiêu?”</i>, <i>“Vay 2 tỷ trong 60 ngày thì chi phí bao nhiêu?”</i>, <i>“Nếu thu giảm 10% thì sao?”</i>.</p>
      <div class="conversation" id="sme-assist-log">${body}</div>
      <div class="chips">${(c.chips || []).map((x) => `<button type="button" class="chip" data-smeq="${esc(x)}" ${c.busy ? 'disabled' : ''}>${esc(x)}</button>`).join('')}</div>
      <form id="sme-assist-form" class="row ask">
        <input id="sme-assist-input" placeholder="Hỏi số liệu hoặc nêu quan điểm về khoản vay…" aria-label="Câu hỏi cho trợ lý số liệu" required maxlength="1000" autocomplete="off" ${c.busy ? 'disabled' : ''}>
        <button class="btn primary" type="submit" ${c.busy ? 'disabled' : ''}>${c.busy ? 'Đang tính…' : 'Gửi ↑'}</button>
      </form>
      ${views ? `<details class="detail" open><summary>Quan điểm của bạn đã lưu</summary>${views}<small>Nói lại bất cứ lúc nào để cập nhật. Chuyên viên ngân hàng có thể tham khảo các thông tin này.</small></details>` : ''}
      <small>Số liệu do engine của hệ thống tính từ hồ sơ hiện tại. Câu hỏi mở và việc tách giả định có thể dùng AI (đã ẩn thông tin định danh). Kết quả chỉ mang tính tham khảo, chưa phải phê duyệt vay.</small>
    </section>`;
  }

  async function loadSmeAssistant() {
    const c = state.smeChat;
    if (c.loading || c.loaded) return;
    c.loading = true;
    try {
      const res = await apiFetch('/api/me/chat');
      c.messages = [{ role: 'bot', text: res.opening }, ...(res.messages || []).map((m) => ({ role: m.role === 'user' ? 'user' : 'bot', text: m.text }))];
      c.pending = res.pending || '';
      c.chips = res.goi_y || [];
      c.views = res.views || [];
      c.error = '';
    } catch (err) {
      c.error = err.message || 'Không tải được trợ lý số liệu.';
    } finally {
      c.loading = false;
      c.loaded = true;
    }
    if (state.step === 2) render();
  }

  async function sendSmeAssistant(rawMsg) {
    const c = state.smeChat;
    const message = String(rawMsg || '').trim();
    if (!message || c.busy) return;
    c.busy = true;
    c.messages.push({ role: 'user', text: message });
    render();
    try {
      const res = await apiFetch('/api/me/chat', { method: 'POST', body: JSON.stringify({ message, pending: c.pending }) });
      c.pending = res.pending || '';
      c.chips = res.goi_y || [];
      c.views = res.views || c.views;
      const note = `${res.nguon === 'ai' ? 'Do AI diễn giải từ số liệu hồ sơ' : 'Tính từ hồ sơ'} lúc ${res.tinh_luc}${(res.da_luu || []).length ? ' · Đã lưu quan điểm của bạn' : ''}`;
      c.messages.push({ role: 'bot', text: res.tra_loi, note, intent: res.y_dinh || null, rewritten: res.dien_giai || '' });
    } catch (err) {
      c.messages.push({ role: 'bot', text: err.message || 'Không xử lý được câu hỏi này.' });
    } finally {
      c.busy = false;
      render();
      el('sme-assist-input')?.focus({ preventScroll: true });
    }
  }

  function renderPriority() {
    const tables = (state.bundle && state.bundle.tables) || {};
    const prof = tables.sme_profile || {};
    const fin = tables.financial_assessment || {};
    const ra = state.riskAppetite || { delta_risk: 0, delta_risk_effective: 0, urgent: false, weights_pp: { dap_ung: 34, chi_phi: 36, kip_tien_do: 16, ky_han: 14 } };
    const cp = state.choicePreview;
    const n = Number(ra.delta_risk || 0);
    const wArr = allocationArr(ra);

    let timingLead = '';
    let timingNote = '';
    if (cp && cp.pool_count) {
      const dlPart = cp.has_deadline ? `Còn ${cp.days_left} ngày tới hạn chi bắt buộc ${day(cp.deadline)}` : 'Hồ sơ không khai báo ngày chi bắt buộc';
      const brPart = cp.bridge_days ? `, tự xoay được thêm ${cp.bridge_days} ngày` : '';
      const chPart = cp.same_fast_and_cheap
        ? `Kênh vừa nhanh nhất vừa rẻ nhất giải ngân sau ${cp.fast_lead_days} ngày.`
        : `Kênh nhanh nhất giải ngân sau ${cp.fast_lead_days} ngày; kênh rẻ nhất sau ${cp.cheap_lead_days} ngày.`;
      timingLead = `<p class="muted">${esc(dlPart + brPart)}. ${esc(chPart)}</p>`;
      timingNote = `<p class="note ${cp.tight ? 'amber' : ''}">${
        !cp.has_deadline
          ? 'Không có hạn chi cố định nên tốc độ ít làm đổi thứ hạng; có thể nghiêng về Rẻ hơn.'
          : cp.tight
            ? `Kênh rẻ nhất trễ hạn chi ${cp.late_by_days} ngày. Nên cân nhắc nghiêng về Nhanh hơn.`
            : 'Kênh rẻ nhất vẫn kịp hạn chi. Nghiêng về Rẻ hơn không làm trễ tiến độ.'
      }</p>`;
    }

    const chips = state.needOk
      ? ['Tôi muốn giảm chi phí', 'Cần giải ngân nhanh', 'Giữ cân bằng', 'Thiếu bao nhiêu tiền?', 'Thử thu nợ, giãn nợ trước khi vay']
      : ['Đúng rồi', 'Chưa đúng', 'Thiếu bao nhiêu tiền?'];

    return `${pageHead('Bạn ưu tiên điều gì?', state.smeId, fin.pham_vi_tu_van, prof.nganh || prof.ten_doanh_nghiep, state.purpose, 2)}
      <div class="gridmain weightsgrid">
        <div class="stack">
          <section class="card">
            <div class="conversation" id="chatbox">
              <div class="bot"><b>Trợ lý so sánh phương án</b><p>Trước khi xếp hạng phương án tài trợ phù hợp, mình cùng xác nhận lại nhu cầu vốn, mục đích sử dụng và khẩu vị ưu tiên của doanh nghiệp nhé.</p></div>
              <div class="bot"><p>${esc(recapText())}</p></div>
              ${state.chat.map(([q, a]) => `<div class="mine">${esc(q)}</div><div class="bot">${esc(a.message)}<small>${a.local ? 'Từ dữ liệu hồ sơ' : a.clarify ? 'Cần làm rõ' : `1-NN TF-IDF · Độ tương đồng ${pct(a.confidence)}`}</small></div>`).join('')}
            </div>
            <div class="chips">${chips.map((x) => `<button type="button" class="chip" data-msg="${esc(x)}">${esc(x)}</button>`).join('')}</div>
            <form id="ask-form" class="row ask">
              <input id="message" placeholder="Nhập ưu tiên hoặc hỏi dòng tiền, công nợ…" aria-label="Câu hỏi" required maxlength="500" autocomplete="off">
              <button class="btn primary" type="submit">Gửi ↑</button>
            </form>
            <small>Bộ phân loại 1-NN TF-IDF 72 mẫu tiếng Việt chạy cục bộ trên máy chủ, không gửi dữ liệu định danh ra ngoài.</small>
            <div class="line subtler">
              <button type="button" class="btn plain small" data-act="back-cashflow">← Xem dòng tiền</button>
              <button type="button" class="btn linebtn small" data-act="copy-accountant" id="accBtn">Sao chép tóm tắt cho kế toán</button>
            </div>
          </section>
          ${renderSmeAssistant()}
        </div>

        <section class="card allocation">
          <div class="line">
            <h2>Rẻ hơn hay nhanh hơn?</h2>
            ${badge(ra.urgent ? 'Chế độ khẩn cấp' : 'Chế độ bình thường', ra.urgent ? 'amber' : '')}
          </div>
          ${timingLead}
          ${timingNote}
          <div class="slide">
            <span>Rẻ hơn</span>
            <input id="slider" aria-label="Rẻ hơn hay nhanh hơn" type="range" min="-12" max="12" step="1" value="${n}">
            <span>Nhanh hơn</span>
          </div>
          <div class="line" style="margin-bottom:8px">
            <small>Mức chọn: <b>Δ = ${sign(n)}</b> (hiệu lực <b>${sign(ra.delta_risk_effective ?? n)}</b>${ra.floor_hit ? ' · chạm sàn an toàn' : ''})</small>
          </div>
          <div class="preset">
            ${[['Rẻ hơn (−12)', -12], ['Mặc định (0)', 0], ['Nhanh hơn (+12)', 12]].map(([lbl, d]) =>
              `<button class="chip" type="button" data-delta="${d}">${esc(lbl)}</button>`
            ).join('')}
          </div>
          <div id="choice-preview-wrap">${renderChoicePreviewBox(cp, n)}</div>
          <details class="detail"><summary>Trọng số chi tiết (${wArr.join(' / ')} %)</summary>
            ${wArr.map((v, i) => kv(`${CRITERIA[i]}${i === 0 || i === 3 ? ' (cố định)' : ''}`, `${v}%`)).join('')}
            <small>Thanh trượt dịch chuyển điểm giữa Chi phí và Kịp tiến độ (mỗi bên tối thiểu 8%${ra.urgent ? ', riêng chế độ khẩn cấp giữ Kịp tiến độ tối thiểu 28%' : ''}).</small>
          </details>
          <button type="button" class="btn primary wide" data-act="confirm-weights">Chọn mức này và xếp hạng →</button>
          <small>Hệ thống sẽ chấm điểm, chạy chấm chéo 4 vai trò và gửi chuyên viên RM rà soát.</small>
        </section>
      </div>`;
  }

  // ==================== KHỐI BẢNG GÓI VAY GẮN NHÃN CHO SME (GIỮ TỪ UI CŨ + ĐỒNG BỘ UI MỚI) ====================

  function renderSmeLabeledPackages(snap, review) {
    if (!snap) return '';
    const st = (review && review.status) || 'cho_rm_duyet';
    const [stText, stCls] = REVIEW_BADGE[st] || ['Đang xử lý', 'pending'];
    const dv = snap.decision_view || {};
    const rmSelected = (review && review.rm_edits && review.rm_edits.selected_code) || dv.selected || '';
    const engineTop = snap.san_pham_engine_de_xuat || '';
    const offers = snap.all_offers || snap.ranking || [];

    const ai = state.aiAdvice && state.aiAdvice.ai ? state.aiAdvice.ai : null;
    const aiMap = {};
    if (ai && Array.isArray(ai.xep_hang)) {
      ai.xep_hang.forEach((x) => { aiMap[x.ma_san_pham] = x; });
    }

    const rowsHtml = offers.map((p) => {
      const tags = [];
      if (st === 'rm_da_duyet' && rmSelected === p.ma_san_pham) {
        tags.push(badge('RM khuyên dùng', 'rmpick'));
      } else if (st === 'cho_rm_duyet' && engineTop === p.ma_san_pham) {
        tags.push(badge('Đề xuất tạm thời #1', 'pending'));
      } else if (engineTop === p.ma_san_pham) {
        tags.push(badge('Đạt kiểm tra cơ sở', 'ok'));
      }
      if (p.rm_da_chinh) {
        tags.push(badge('RM đã điều chỉnh số tiền', 'edited'));
      }
      if (p.nha_cung_cap === 'VPBank') {
        tags.push(badge('VPBank', 'vpb'));
      }
      tags.push(badge(TIER_LABEL[p.nhom_phu] || 'Đủ ĐK', ''));

      const bList = humanBlockers(p.safety_blockers);
      const safetyCell = bList.length
        ? `${badge('Vướng điều kiện', 'amber')}<small style="white-space:normal;max-width:250px">${esc(bList.join('; '))}</small>`
        : badge(st === 'rm_da_duyet' && rmSelected === p.ma_san_pham ? 'Đã duyệt tư vấn' : 'Đạt an toàn cơ sở', 'ok');

      const aiRow = aiMap[p.ma_san_pham];
      return `<tr class="${rmSelected === p.ma_san_pham && st === 'rm_da_duyet' ? 'picked' : ''}">
        <td><b>#${p.hang}</b></td>
        <td style="white-space:normal;min-width:190px">
          <b>${esc(p.ten_san_pham || p.ma_san_pham)}</b>
          <small>${esc(p.ma_san_pham)} · ${esc(p.nha_cung_cap)}</small>
          <div class="pkg-tags">${tags.join('')}</div>
        </td>
        <td>${cash(p.so_tien_tai_tro_vnd)}${p.thieu_von_vnd > 0 ? `<small>Chưa phủ: ${units(p.thieu_von_vnd)}</small>` : ''}</td>
        <td>${pct(p.ty_le_dap_ung)}</td>
        <td>${cash(p.chi_phi_uoc_tinh_vnd)}<small>${pct(p.lai_suat_nam)}/năm</small></td>
        <td>${p.so_ngay_giai_ngan ?? '—'} ngày<small>${Number(p.kip_tien_do) ? 'Kịp hạn' : 'Trễ hạn chi'}</small></td>
        <td><strong>${num(p.diem, 2)}</strong></td>
        <td>${safetyCell}</td>
        ${ai ? `<td style="white-space:normal;min-width:220px;text-align:left">${aiRow ? esc(aiRow.nhan_xet) : '—'}</td>` : ''}
      </tr>`;
    }).join('');

    let aiSummaryHtml = '';
    if (ai) {
      const bc = ai.bao_cao || {};
      aiSummaryHtml = `<div class="note" style="margin-top:14px">
        <b>AI giải thích phương án:</b> ${esc(ai.tom_tat || '')}
        ${bc.phuong_an_va_rui_ro ? `<p style="margin-top:6px">${esc(bc.phuong_an_va_rui_ro)}</p>` : ''}
        ${(ai.giai_phap && ai.giai_phap.length) ? `<p style="margin-top:6px"><b>Gợi ý cải thiện:</b> ${esc(ai.giai_phap.map((g) => `${g.hanh_dong} (cho ${g.goi_muc_tieu})`).join(' · '))}</p>` : ''}
      </div>`;
    }

    return `<section class="card sectiongap">
      <div class="pkg-banner">
        <div>
          <p class="eyebrow">Danh sách phương án tài trợ được xếp hạng</p>
          <h2>Các gói vay theo hồ sơ doanh nghiệp</h2>
        </div>
        <div class="row">
          ${badge(`Trạng thái: ${stText}`, stCls)}
          ${badge(`${offers.length} gói đủ điều kiện Phụ lục A`)}
        </div>
      </div>
      <p class="muted">Các gói vay được gắn nhãn theo kết quả sàng lọc của hệ thống và trạng thái rà soát của chuyên viên RM. Thứ hạng, số tiền và chi phí do Engine tất định tính toán.</p>
      ${offers.length
        ? table(
          ['Hạng', 'Gói vay & Nhãn', 'Số tiền tài trợ', 'Mức phủ', 'Lãi + phí', 'Giải ngân', 'Điểm', 'Trạng thái an toàn', ...(ai ? ['AI nhận xét'] : [])],
          rowsHtml
        )
        : '<p class="note">Không phát sinh gói vay cần xếp hạng cho hồ sơ này (doanh nghiệp không cần vay thêm hoặc chưa có sản phẩm đạt Phụ lục A).</p>'}
      ${offers.length ? `<div class="row" style="margin-top:10px">
        <button type="button" class="btn linebtn small" data-act="ask-ai-advisor">${ai ? 'Cập nhật lời giải thích AI' : '✧ Nhờ AI giải thích các gói vay'}</button>
        <small style="margin:0">Chỉ hiển thị cho doanh nghiệp tham khảo, không thay đổi thứ hạng hay số liệu.</small>
      </div>` : ''}
      ${aiSummaryHtml}
    </section>`;
  }

  // ==================== CÁC HÀM RENDER BÁO CÁO CHUNG CHO SME & RM ====================

  function rmEditsNoticeHtml(reviewOrSnap) {
    const r = (reviewOrSnap && reviewOrSnap.rm_edits) || (state.review && state.review.rm_edits);
    const note = (state.review && state.review.ghi_chu_gui_sme) || (r && r.note) || '';
    if (!r && !note) return '';
    return `<div class="note rmdone">
      <b>${r && r.changes && r.changes.length ? 'Chuyên viên ngân hàng đã rà soát và điều chỉnh nội dung' : 'Ý kiến của chuyên viên ngân hàng'}</b>
      ${r && r.changes && r.changes.length ? bullet(r.changes) : ''}
      ${note ? `<p style="margin-top:6px"><b>Lời nhắn gửi doanh nghiệp:</b> ${esc(note)}</p>` : ''}
      ${r && r.stale ? '<small>Lưu ý: Các chỉ số mô phỏng stress bên dưới là của phương án hệ thống tính ban đầu trước khi điều chỉnh số tiền/sản phẩm.</small>' : ''}
    </div>`;
  }

  function renderOfferSourcesHtml(offer) {
    const srcs = parseOfferSources(offer);
    if (!srcs.length) {
      return '<p class="muted">Chưa đối soát được nguồn thu định danh (hóa đơn/đơn hàng) có mã và ngày khớp hoàn toàn với lịch hoàn trả của phương án này.</p>';
    }
    return srcs.map((x) => kv(sourceItemLabel(x), cash(x.amount))).join('') +
      '<small>Khoản thu dự kiến đã nằm trong dòng tiền 26 tuần (không cộng trùng vào số dư). RM cần xác minh chứng từ gốc và ngày thu thực tế.</small>';
  }

  function renderOfferRiskHtml(offer) {
    if (offer.post_min_balance_vnd === '' || offer.post_min_balance_vnd == null) {
      return '<p class="muted">Chưa đủ dữ liệu lịch hoàn trả trong 26 tuần để mô phỏng số dư sau vay.</p>';
    }
    const delayInvalid = offer.delay_simulation_status === 'INSUFFICIENT_DATA';
    const stressNeg = Number(offer.stress_risk) === 1;
    return `<h3>Đáy dòng tiền sau tài trợ</h3>
      ${kv('Kịch bản cơ sở', cash(offer.post_min_balance_vnd))}
      ${kv('Thu giảm 5%, chi tăng 5%', cash(offer.stress_5pct_min_vnd))}
      ${kv('Khách trả chậm theo lịch sử', delayInvalid ? 'Chưa đủ lịch sử trả chậm' : cash(offer.stress_delay_min_vnd))}
      ${offer.delayed_beyond ? '<p class="note">Có khoản thu bị trễ vượt ra ngoài cửa sổ 26 tuần.</p>' : ''}
      ${stressNeg ? '<p class="note amber">Kịch bản bất lợi làm số dư âm. Cần xác minh lịch thu thực tế và nguồn dự phòng trước khi lập hồ sơ.</p>' : ''}`;
  }

  function renderConditionalBox(snap) {
    const dv = snap.decision_view || {};
    const offers = snap.all_offers || snap.ranking || [];
    if (dv.selected || !dv.reference) return '';
    const pick = offers.find((o) => o.ma_san_pham === dv.reference);
    if (!pick) return '';
    const rawCodes = String(pick.safety_blockers || '').split('|').filter(Boolean);
    if (!rawCodes.length || rawCodes.includes('STRUCTURAL_DEFICIT')) return '';
    const got = Number(pick.repayment_source_total_vnd || 0);
    const owe = Number(pick.repayment_total_vnd || (Number(pick.so_tien_tai_tro_vnd) + Number(pick.chi_phi_uoc_tinh_vnd)));
    const gap = Math.max(0, owe - got);

    const fixes = rawCodes.map((code) => {
      if (code === 'NAMED_SOURCE_INSUFFICIENT' || code === 'NAMED_SOURCE_MISSING') {
        return `Bổ sung nguồn trả đối soát được thêm ${cash(gap)} có ngày thu trước ${day(pick.ngay_tra_no_tham_chieu)} (xác nhận công nợ của người mua, hợp đồng hoặc đơn hàng). Hiện mới đối soát được ${cash(got)} trên tổng ${cash(owe)} gốc, lãi và phí.`;
      }
      if (code === 'POST_FINANCING_BELOW_BUFFER' || code === 'POST_FINANCING_NEGATIVE') {
        return 'Bổ sung nguồn bù hoặc giãn khoản chi để số dư sau khi trả nợ không xuống dưới mức đệm an toàn.';
      }
      if (code === 'LATE_DISBURSEMENT_OR_BRIDGE_UNVERIFIED') {
        return 'Xác nhận khả năng tự xoay hoặc đàm phán lùi ngày chi bắt buộc với nhà cung cấp cho khớp ngày giải ngân.';
      }
      if (code === 'FUNDING_GAP_UNVERIFIED') {
        return `Chứng minh nguồn bù cho phần nhu cầu chưa phủ (${cash(pick.thieu_von_vnd)}) từ vốn chủ hoặc khoản thu sớm.`;
      }
      return BLOCKER_TEXT[code] || code;
    });

    return `<div class="cond">
      <b>Khuyến nghị có điều kiện</b>
      <p>Có thể xem xét ${esc(pick.ma_san_pham)} · ${esc(pick.ten_san_pham || pick.nha_cung_cap)}, số tiền ${cash(pick.so_tien_tai_tro_vnd)}, nếu đáp ứng:</p>
      <ol>${fixes.map((f) => `<li>${esc(f)}</li>`).join('')}</ol>
      <small>Đây là điều kiện để RM lập hồ sơ thẩm định, không phải cam kết phê duyệt tín dụng.</small>
    </div>`;
  }

  function renderVpbCompare(snap) {
    const fin = snap.sme_summary || {};
    if (fin.pham_vi_tu_van !== 'thi_truong') return '';
    const offers = snap.all_offers || snap.ranking || [];
    const dv = snap.decision_view || {};
    const topCode = dv.selected || dv.reference || (offers[0] && offers[0].ma_san_pham);
    const top = offers.find((o) => o.ma_san_pham === topCode);
    if (!top) return '';
    if (top.nha_cung_cap === 'VPBank') {
      return `<h3>Đối chiếu VPBank</h3><p>Phương án đứng đầu hiện là sản phẩm của VPBank (${esc(top.ma_san_pham)}), được chấm trên cùng bộ trọng số với toàn thị trường.</p>`;
    }
    const vpb = offers.find((o) => o.nha_cung_cap === 'VPBank' && o.ma_san_pham !== top.ma_san_pham);
    if (!vpb) {
      return '<h3>Đối chiếu VPBank</h3><p>Hiện chưa có sản phẩm VPBank nào trong danh sách đạt điều kiện sàng lọc hồ sơ (xem chi tiết tại tab So sánh).</p>';
    }
    const rows = [
      ['Số tiền đề xuất', (o) => cash(o.so_tien_tai_tro_vnd)],
      ['Lãi + phí ước tính', (o) => cash(o.chi_phi_uoc_tinh_vnd)],
      ['Lãi suất năm', (o) => pct(o.lai_suat_nam)],
      ['Chờ giải ngân', (o) => `${o.so_ngay_giai_ngan} ngày`],
      ['Thời gian dùng vốn', (o) => `${o.so_ngay_su_dung_von} ngày`],
      ['Bảo đảm', (o) => COLLATERAL_LABELS[o.yeu_cau_tsbd] || o.yeu_cau_tsbd || '—'],
      ['Điểm xếp hạng', (o) => num(o.diem, 2)],
      ['Kiểm tra an toàn', (o) => (o.safety_blockers ? 'Chưa đạt' : 'Đạt')],
    ];
    const tips = [];
    const vpbFee = Number(vpb.so_tien_tai_tro_vnd) * Number(vpb.phi_pct || 0);
    const be = vpb.so_ngay_su_dung_von
      ? (Number(top.chi_phi_uoc_tinh_vnd) - vpbFee) / (Number(vpb.so_tien_tai_tro_vnd) * Number(vpb.so_ngay_su_dung_von) / 365)
      : null;
    if (Number(vpb.chi_phi_uoc_tinh_vnd) > Number(top.chi_phi_uoc_tinh_vnd)) {
      tips.push(be && be > 0
        ? `Lãi suất năm của ${vpb.ma_san_pham} cần về khoảng ${pct(be)} (hiện ${pct(vpb.lai_suat_nam)}) để tổng chi phí tương đương ${top.ma_san_pham}.`
        : `Phí khoản vay ban đầu của ${vpb.ma_san_pham} cao hơn tổng chi phí của ${top.ma_san_pham}.`);
    } else {
      tips.push(`${vpb.ma_san_pham} có chi phí thấp hơn ${cash(Number(top.chi_phi_uoc_tinh_vnd) - Number(vpb.chi_phi_uoc_tinh_vnd))} nhưng xếp sau do tiêu chí mức phủ hoặc kỳ hạn.`);
    }
    if (Number(vpb.so_ngay_giai_ngan) < Number(top.so_ngay_giai_ngan)) {
      tips.push(`${vpb.ma_san_pham} giải ngân nhanh hơn ${Number(top.so_ngay_giai_ngan) - Number(vpb.so_ngay_giai_ngan)} ngày — phù hợp hơn nếu doanh nghiệp cần vốn gấp.`);
    }
    if (['khong', 'tuy_chon'].includes(vpb.yeu_cau_tsbd) && !['khong', 'tuy_chon'].includes(top.yeu_cau_tsbd)) {
      tips.push(`${vpb.ma_san_pham} linh hoạt hơn về tài sản bảo đảm (không bắt buộc cầm cố ${(COLLATERAL_LABELS[top.yeu_cau_tsbd] || 'tài sản cứng').toLowerCase()}).`);
    }

    return `<h3>Đối chiếu VPBank</h3>
      <div class="tablewrap"><table class="vs">
        <thead><tr><th>Tiêu chí</th><th>${esc(top.ma_san_pham)}<small>Đứng đầu · ${esc(top.nha_cung_cap)}</small></th><th class="vpbcol">${esc(vpb.ma_san_pham)}<small>VPBank gần nhất (#${vpb.hang})</small></th></tr></thead>
        <tbody>${rows.map(([k, fn]) => `<tr><td>${esc(k)}</td><td>${esc(fn(top))}</td><td class="vpbcol">${esc(fn(vpb))}</td></tr>`).join('')}</tbody>
      </table></div>
      <b>Điều kiện để sản phẩm VPBank trở thành lựa chọn tối ưu hơn</b>
      ${bullet(tips)}`;
  }

  function renderVpbExplainForRm(snap) {
    const fin = snap.sme_summary || {};
    if (fin.pham_vi_tu_van !== 'thi_truong') return '';
    const offers = snap.all_offers || snap.ranking || [];
    const rejected = snap.rejected_eligibility || [];
    const w = (snap.risk_appetite && snap.risk_appetite.weights_pp) || { dap_ung: 34, chi_phi: 36, kip_tien_do: 16, ky_han: 14 };
    const wrap = (lead, body) => `<div class="vpbx"><h3>Vì sao VPBank ở vị trí này (Phân tích chuyên viên)</h3><p><b>${esc(lead)}</b></p>${body}<small>Trọng số ${w.dap_ung}/${w.chi_phi}/${w.kip_tien_do}/${w.ky_han} áp dụng công bằng cho mọi ngân hàng theo quy tắc tất định.</small></div>`;

    if (!offers.length) {
      const vpbRej = rejected.filter((x) => String(x.ma_san_pham).includes('VPB'));
      return wrap(
        'Hồ sơ hiện không có bảng xếp hạng gói vay.',
        vpbRej.length ? bullet(vpbRej.slice(0, 3).map((x) => `${x.ma_san_pham} bị loại bởi ${x.rule_dau_tien}: ${x.tat_ca_ly_do}`)) : ''
      );
    }
    const top = offers[0];
    const isTop = top.nha_cung_cap === 'VPBank';
    const other = isTop ? offers[1] : offers.find((o) => o.nha_cung_cap === 'VPBank');
    if (!other) {
      if (isTop) return wrap(`${top.ma_san_pham} của VPBank đứng đầu và là phương án duy nhất đạt sàng lọc.`, '');
      const vpbRej = rejected.filter((x) => String(x.ma_san_pham).includes('VPB'));
      return wrap(
        'Không có sản phẩm VPBank nào đạt điều kiện sàng lọc Phụ lục A.',
        vpbRej.length ? bullet(vpbRej.slice(0, 3).map((x) => `${x.ma_san_pham} bị chặn tại ${x.rule_dau_tien}: ${x.tat_ca_ly_do}`)) : ''
      );
    }

    const a = top;
    const b = other;
    const ptsA = a.diem_thanh_phan || [0, 0, 0, 0];
    const ptsB = b.diem_thanh_phan || [0, 0, 0, 0];
    const why = [
      `${a.ma_san_pham} phủ ${pct(a.ty_le_dap_ung)}, ${b.ma_san_pham} phủ ${pct(b.ty_le_dap_ung)} nhu cầu.`,
      `Lãi + phí ${units(a.chi_phi_uoc_tinh_vnd)} (${pct(a.lai_suat_nam)}/năm) so với ${units(b.chi_phi_uoc_tinh_vnd)} (${pct(b.lai_suat_nam)}/năm).`,
      `Thời gian giải ngân ${a.so_ngay_giai_ngan} ngày (${Number(a.kip_tien_do) ? 'kịp hạn' : 'trễ hạn'}) so với ${b.so_ngay_giai_ngan} ngày (${Number(b.kip_tien_do) ? 'kịp hạn' : 'trễ hạn'}).`,
      `Dùng vốn ${a.so_ngay_su_dung_von}/${a.ky_han_toi_da_ngay} ngày so với ${b.so_ngay_su_dung_von}/${b.ky_han_toi_da_ngay} ngày${a.phat_ky_han || b.phat_ky_han ? ' (có phạt vượt 1,25× kỳ hạn)' : ''}.`,
    ];
    const rows = CRITERIA.map((crit, i) => {
      const dlt = Number(ptsB[i] || 0) - Number(ptsA[i] || 0);
      return `<tr><td>${esc(crit)}</td><td>${num(ptsA[i], 2)}</td><td class="vpbcol">${num(ptsB[i], 2)}</td><td class="${dlt < 0 ? 'negative' : ''}">${dlt ? (dlt > 0 ? '+' : '') + num(dlt, 2) : '0'}</td><td>${esc(why[i])}</td></tr>`;
    }).join('');
    const gap = Number(b.diem) - Number(a.diem);
    const worstIdx = [0, 1, 2, 3].sort((i, j) => (Number(ptsB[i] || 0) - Number(ptsA[i] || 0)) - (Number(ptsB[j] || 0) - Number(ptsA[j] || 0)))[0];
    const lead = isTop
      ? `${a.ma_san_pham} của VPBank dẫn đầu, cao hơn ${b.ma_san_pham} ${num(-gap, 2)} điểm.`
      : `${b.ma_san_pham} của VPBank xếp hạng #${b.hang}, thấp hơn ${a.ma_san_pham} ${num(-gap, 2)} điểm (chênh lệch lớn nhất ở tiêu chí ${CRITERIA[worstIdx]}).`;

    return wrap(
      lead,
      `<div class="tablewrap"><table class="vs">
        <thead><tr><th>Tiêu chí</th><th>${esc(a.ma_san_pham)}<small>Hạng #${a.hang}</small></th><th class="vpbcol">${esc(b.ma_san_pham)}<small>Hạng #${b.hang}</small></th><th>Chênh điểm</th><th>Giải thích</th></tr></thead>
        <tbody>${rows}</tbody>
      </table></div>`
    );
  }

  function renderNonCreditTable(snap) {
    const pos = snap.position || {};
    const rows = [];
    if (pos.overdue_ar > 0) {
      rows.push(['Thu hồi công nợ quá hạn', cash(pos.overdue_ar), 'Không tốn phí', 'Phụ thuộc khách hàng', 'Không cần', 'Có thể thu chậm hơn dự kiến']);
    }
    rows.push([
      `Đề nghị khách hàng thanh toán sớm${pos.earliest_ar_id ? ` · ${pos.earliest_ar_id}` : ''}`,
      'Cần xác nhận',
      'Chiết khấu thanh toán sớm (thỏa thuận)',
      'Theo thỏa thuận',
      'Không cần',
      'Khách hàng có thể từ chối',
    ]);
    rows.push([
      `Giãn hạn trả nhà cung cấp${pos.next_due ? ` · hạn ${day(pos.next_due)}` : ''}`,
      'Cần xác nhận',
      'Có thể mất chiết khấu mua hàng',
      pos.next_due ? `Trước ${day(pos.next_due)}` : 'Thương lượng',
      'Không cần',
      'Ảnh hưởng hạn mức mua chịu kỳ sau',
    ]);
    rows.push(['Bổ sung vốn chủ hoặc điều chỉnh lịch chi', 'Chủ DN xác nhận', 'Chi phí cơ hội vốn chủ', 'Chủ động ngay', 'Không cần', 'Giảm dự phòng cá nhân của chủ DN']);
    return `<h3>Phương án không vay mới</h3>
      ${table(['Phương án', 'Số tiền', 'Chi phí', 'Thời gian', 'Bảo đảm', 'Rủi ro'], rows.map((r) => `<tr>${r.map((t) => `<td>${esc(t)}</td>`).join('')}</tr>`).join(''))}
      <small>Các khoản "Cần xác nhận" chưa được trừ khỏi nhu cầu vốn cho đến khi có xác nhận chính thức của đối tác.</small>`;
  }

  function renderSummaryDetail(snap, isRm) {
    const dv = snap.decision_view || {};
    const offers = snap.all_offers || snap.ranking || [];
    const code = dv.selected || dv.reference || (offers[0] && offers[0].ma_san_pham) || '';
    const pick = offers.find((o) => o.ma_san_pham === code);
    const cf = snap.cashflow || {};
    const fin = snap.sme_summary || {};
    const cred = snap.ho_so_tin_dung || {};
    const docs = snap.documents || [];
    const weeks = snap.weekly_26 || [];

    return `<div class="gridmain">
      <div class="stack">
        <section class="card">
          <p class="eyebrow">${dv.selected ? 'Phương án đề xuất xem xét' : 'Kết luận tư vấn hệ thống'}</p>
          <h2 class="decision">${esc(dv.title || '')}</h2>
          <p>${esc(dv.reason || '')}</p>
          ${!isRm ? rmEditsNoticeHtml(snap) : ''}
          ${renderConditionalBox(snap)}
          ${pick ? `<div class="highlight">
            <small>${dv.selected ? 'Phương án đạt kiểm tra cơ sở' : 'Phương án tham chiếu gần nhất · Còn điều kiện cần bổ sung'}</small>
            <h3>${esc(pick.ten_san_pham || pick.ma_san_pham)} · ${esc(pick.ma_san_pham)} (${esc(pick.nha_cung_cap)})</h3>
            ${kv('Số tiền đề xuất xem xét', cash(pick.so_tien_tai_tro_vnd))}
            ${kv('Lãi và phí ước tính', cash(pick.chi_phi_uoc_tinh_vnd))}
            ${kv('Nhận tiền sớm nhất nếu được duyệt', day(pick.ngay_giai_ngan_gia_dinh))}
            ${kv('Dự kiến hoàn trả', day(pick.ngay_tra_no_tham_chieu))}
            ${kv('Thời gian sử dụng vốn', `${pick.so_ngay_su_dung_von} ngày`)}
            ${kv('Phần nhu cầu chưa phủ', cash(pick.thieu_von_vnd))}
            <p class="muted">${esc(rateSourceText(pick))}</p>
          </div>
          <h3>Nguồn trả và ngày dự kiến</h3>
          ${renderOfferSourcesHtml(pick)}
          ${renderOfferRiskHtml(pick)}
          ${pick.order_net_benefit_vnd != null ? kv('Biên gộp đơn hàng trừ chi phí vốn (giả định)', cash(pick.order_net_benefit_vnd)) : ''}` : ''}
          ${renderVpbCompare(snap)}
        </section>
        <section class="card">
          <h2>Hành động ngoài tín dụng</h2>
          ${bullet(dv.actions || [])}
          <small>Các thay đổi trên cần đối tác hoặc chủ doanh nghiệp xác nhận trước khi điều chỉnh dự báo dòng tiền.</small>
        </section>
      </div>

      <div class="stack">
        <section class="card">
          <h2>Căn cứ tư vấn</h2>
          ${kv('Số dư khả dụng đầu kỳ', cash(cf.tien_kha_dung_dau_ky_vnd))}
          ${kv('Thiếu hụt thực tế', cash(cf.tham_hut_thuc_te_vnd))}
          ${kv(`Đáy dòng tiền (Tuần ${cf.tuan_so_du_thap_nhat || '—'})`, cash(cf.so_du_thap_nhat_vnd))}
          ${kv('Mức đệm an toàn BTC', cash(cf.muc_an_toan_btc_vnd))}
          ${kv('Nhu cầu vốn có đệm', cash(cf.nhu_cau_von_btc_vnd))}
          ${kv('Ngày chi trọng yếu', day(fin.ngay_chi_trong_yeu))}
          ${kv('Thời gian tự xoay', `${fin.so_ngay_co_the_tu_xoay ?? 0} ngày`)}
          ${kv('Biên lợi nhuận gộp', pct(fin.loi_nhuan_gop_pct))}
          ${kv('Chi phí vận hành / Doanh thu', pct(fin.chi_phi_van_hanh_tren_doanh_thu))}
          ${kv('Dư nợ hiện hữu', cash(cred.du_no_hien_huu_vnd))}
          ${kv('Nhóm nợ CIC', cred.nhom_no_cic ?? '—')}
          ${weeks.length ? `<details class="detail"><summary>Bảng số liệu dòng tiền 26 tuần</summary>
            ${table(['Tuần', 'Thu', 'Chi', 'Số dư cuối'], weeks.map((w) => `<tr><td>${w.tuan}</td><td>${num(w.thu_ky_vong_vnd)}</td><td>${num(w.chi_ky_vong_vnd)}</td><td class="${Number(w.so_du_cuoi_vnd) < 0 ? 'negative' : ''}">${num(w.so_du_cuoi_vnd)}</td></tr>`).join(''))}
          </details>` : ''}
        </section>
        <section class="card">
          <h2>Kiểm tra trước khi tư vấn</h2>
          ${bullet(snap.triggers || snap.canh_bao_he_thong || [])}
          ${kv('Chứng từ pháp lý chung còn thiếu', `${docs.filter((x) => x.trang_thai === 'thieu').length} / ${docs.length}`)}
        </section>
      </div>
    </div>`;
  }

  function renderComparisonsTab(snap, isRm) {
    const offers = snap.all_offers || snap.ranking || [];
    const dv = snap.decision_view || {};
    const selected = dv.selected || '';
    const ra = snap.risk_appetite || { delta_risk: 0, delta_risk_effective: 0, weights_pp: { dap_ung: 34, chi_phi: 36, kip_tien_do: 16, ky_han: 14 } };
    const wArr = allocationArr(ra);
    const rejected = snap.rejected_eligibility || [];
    const sens = snap.sensitivity || [];

    const offerDetailHtml = (o) => {
      const pts = o.diem_thanh_phan || [];
      const bList = humanBlockers(o.safety_blockers);
      return `<details class="detail"><summary>${esc(o.ma_san_pham)} · ${esc(o.ten_san_pham || o.nha_cung_cap)} (Hạng #${o.hang})</summary>
        <div class="twocol">
          <div>
            ${kv('Nhà cung cấp', o.nha_cung_cap)}
            ${kv('Yêu cầu bảo đảm', COLLATERAL_LABELS[o.yeu_cau_tsbd] || o.yeu_cau_tsbd || '—')}
            ${kv('Trần hạn mức áp dụng', cash(o.tran_ap_dung_vnd))}
            ${o.gia_tri_nguon_vnd !== '' ? kv('Giá trị nguồn cơ sở', cash(o.gia_tri_nguon_vnd)) : ''}
            ${kv('Tỷ lệ ứng trước', pct(o.ty_le_ung_truoc))}
            ${kv('Số tiền đề xuất', cash(o.so_tien_tai_tro_vnd))}
            ${kv('Giải ngân sớm nhất', day(o.ngay_giai_ngan_gia_dinh))}
            ${kv('Hạn chi tham chiếu', day(o.ngay_chi_dung_de_tinh))}
            ${kv('Kỳ hạn tối đa sản phẩm', `${o.ky_han_toi_da_ngay} ngày`)}
            ${kv('Ngày hoàn trả dự kiến', day(o.ngay_tra_no_tham_chieu))}
            ${kv('Lãi suất năm áp dụng', pct(o.lai_suat_nam))}
            ${kv('Tiền lãi ước tính', cash(o.tien_lai_vnd))}
            ${kv(`Phí khoản vay (${pct(o.phi_pct)})`, cash(o.phi_khoan_vay_vnd))}
            ${kv('Tổng chi phí (lãi + phí)', cash(o.chi_phi_uoc_tinh_vnd))}
            <p class="muted">${esc(rateSourceText(o))}</p>
          </div>
          <div>
            ${pts.length ? `<h3>Điểm thành phần</h3>
              ${pts.map((pt, i) => kv(CRITERIA[i], `${num(pt, 2)} / ${wArr[i]}`)).join('')}
              ${kv('Điểm phạt kỳ hạn', o.phat_ky_han || 0)}
              ${kv('Tổng điểm so sánh', num(o.diem, 2))}` : ''}
            <h3>Điều kiện an toàn</h3>
            ${bList.length ? bullet(bList) : badge('Đạt kiểm tra cơ sở', 'ok')}
            ${renderOfferSourcesHtml(o)}
            ${renderOfferRiskHtml(o)}
          </div>
        </div>
      </details>`;
    };

    const dEff = Number(ra.delta_risk_effective ?? 0);
    const leanText = dEff < 0
      ? `Doanh nghiệp ưu tiên giảm chi phí nên chuyển ${-dEff} điểm % từ Kịp tiến độ sang Chi phí.`
      : dEff > 0
        ? `Doanh nghiệp ưu tiên nhận tiền kịp hạn nên chuyển ${dEff} điểm % từ Chi phí sang Kịp tiến độ.`
        : 'Doanh nghiệp chọn mức cân bằng mặc định giữa Chi phí và Kịp tiến độ.';

    return `<section class="card">
      <div class="line">
        <h2>Phương án theo trọng số đã xác nhận</h2>
        ${badge(`${offers.length} đủ điều kiện hồ sơ`)}
      </div>
      <p>Điểm số dùng để xếp hạng trong từng nhóm mức phủ nhu cầu vốn. Các gói còn vướng điều kiện an toàn cần bổ sung bằng chứng trước khi cấp tín dụng.</p>
      ${offers.length ? table(
        ['Hạng', 'Sản phẩm', 'Đề xuất (₫)', 'Đáp ứng', 'Lãi + phí (₫)', 'Chờ giải ngân', 'Dùng vốn', 'Bảo đảm', 'Rủi ro stress', 'Điểm', 'An toàn'],
        offers.map((o) => {
          const stressCell = o.post_min_balance_vnd === '' || o.post_min_balance_vnd == null
            ? 'Chưa mô phỏng'
            : Number(o.stress_risk) ? '<span class="negative">Âm khi stress</span>' : 'Chịu được stress';
          return `<tr class="${selected === o.ma_san_pham ? 'picked' : ''}">
            <td>#${o.hang}</td>
            <td><b>${esc(o.ma_san_pham)}</b><small>${esc(o.nha_cung_cap)}${o.nha_cung_cap === 'VPBank' ? badge('VPBank', 'vpb') : ''}</small></td>
            <td>${num(o.so_tien_tai_tro_vnd)}</td>
            <td>${pct(o.ty_le_dap_ung)}</td>
            <td>${num(o.chi_phi_uoc_tinh_vnd)}</td>
            <td>${o.so_ngay_giai_ngan} ngày</td>
            <td>${o.so_ngay_su_dung_von} ngày</td>
            <td>${esc(COLLATERAL_LABELS[o.yeu_cau_tsbd] || o.yeu_cau_tsbd || '—')}</td>
            <td>${stressCell}</td>
            <td><strong>${num(o.diem, 2)}</strong></td>
            <td>${o.safety_blockers ? badge('Chưa đạt', 'amber') : badge('Có điều kiện', 'ok')}</td>
          </tr>`;
        }).join('')
      ) : '<p>Không có sản phẩm đủ điều kiện hồ sơ.</p>'}
      ${isRm ? renderVpbExplainForRm(snap) : ''}
      ${renderNonCreditTable(snap)}
      ${offers.map(offerDetailHtml).join('')}
      <details class="detail"><summary>Điều kiện loại theo Phụ lục A · ${rejected.length} sản phẩm</summary>
        ${rejected.length ? rejected.map((x) => kv(`${x.ma_san_pham} · ${x.rule_dau_tien}`, x.tat_ca_ly_do)).join('') : '<p class="muted">Không có sản phẩm nào bị loại.</p>'}
      </details>
    </section>

    <div class="twocol sectiongap">
      <section class="card">
        <h2>Độ nhạy của ba vị trí đầu</h2>
        <p>Giữ nguyên dữ liệu hồ sơ và điều kiện sản phẩm, thử thay đổi khẩu vị ưu tiên Δ:</p>
        ${sens.map((row) => kv(`Δ ${sign(row.delta)}`, (row.top && row.top.length) ? row.top.join('  ·  ') : 'Chưa có thứ hạng')).join('')}
      </section>
      <section class="card">
        <h2>Trọng số được sử dụng</h2>
        ${CRITERIA.map((c, i) => kv(c, `${wArr[i]}%`)).join('')}
        <h3>Vì sao có bộ trọng số này</h3>
        ${bullet([
          `Mục đích sử dụng vốn: ${snap.purpose_label || 'Vốn lưu động'}. Nhu cầu có đệm ${cash(snap.nhu_cau_von_vnd)}.`,
          `Đáp ứng ${wArr[0]}% & Kỳ hạn ${wArr[3]}% (cố định theo chế độ ${ra.urgent ? 'khẩn cấp' : 'bình thường'}).`,
          leanText,
          ra.floor_hit ? `Độ dịch chuyển chọn Δ ${sign(ra.delta_risk)}, áp dụng hiệu lực Δ ${sign(dEff)} do chạm ngưỡng sàn an toàn.` : `Độ dịch chuyển hiệu lực Δ ${sign(dEff)}.`,
        ])}
      </section>
    </div>`;
  }

  function renderDocumentsTab(snap, isRm, extraDocsFromRm) {
    const prof = snap.sme_profile || {};
    const cred = snap.ho_so_tin_dung || {};
    const docs = snap.documents || [];
    const ownDocs = docs.filter((x) => x.ma_ho_so !== 'sao_ke');
    const stDoc = docs.find((x) => x.ma_ho_so === 'sao_ke');
    const offers = (snap.all_offers || snap.ranking || []).slice(0, 3);
    const askedList = (state.rmEdit && state.rmEdit.docs) || extraDocsFromRm || [];

    const docLine = (x) => {
      const miss = x.trang_thai === 'thieu';
      const stBadge = miss ? badge('Cần bổ sung', 'amber') : badge('Đã cung cấp', 'ok');
      if (!isRm) {
        return `<div class="kv"><div>${esc(x.ten_ho_so)}<small>${esc(x.ma_ho_so)}</small></div>${stBadge}</div>`;
      }
      const alreadyAsked = askedList.includes(x.ten_ho_so);
      const pendingCase = state.rmCase && state.rmCase.status === 'cho_rm_duyet';
      return `<div class="kv">
        <div>${esc(x.ten_ho_so)}<small>${esc(x.ma_ho_so)}</small></div>
        <div class="docact">
          ${stBadge}
          ${miss && pendingCase ? `<button class="btn linebtn small" type="button" data-reqdoc="${esc(x.ten_ho_so)}" ${alreadyAsked ? 'disabled' : ''}>${alreadyAsked ? 'Đã đưa vào yêu cầu' : 'Yêu cầu khách bổ sung'}</button>` : ''}
        </div>
      </div>`;
    };

    return `<section class="card">
      <h2>Chứng từ hồ sơ tín dụng</h2>
      <p>Trạng thái ghi nhận từ danh mục <code>credit_file_items</code> của doanh nghiệp. Chuyên viên RM cần đối chiếu bản gốc và tính hợp lệ pháp lý khi thẩm định.</p>
      <div class="doccols" style="margin-top:14px">
        <div>
          <h3>Ngân hàng tự tra cứu / đối soát</h3>
          ${kv('Sao kê tài khoản chính', cred.ngan_hang_chinh === 'VPBank' ? 'VPBank có sẵn nội bộ' : `Khách hàng cung cấp (${cred.ngan_hang_chinh || 'NH khác'})${stDoc && stDoc.trang_thai === 'thieu' ? ' · cần bổ sung' : ''}`)}
          ${kv('Báo cáo tín dụng CIC', 'Tra cứu sau khi doanh nghiệp ủy quyền')}
          ${kv('Hóa đơn điện tử', Number(prof.co_hoa_don_dien_tu) ? 'Có thể đối soát điện tử' : 'Doanh nghiệp chưa sử dụng')}
        </div>
        <div>
          <h3>Khách hàng cung cấp</h3>
          ${ownDocs.map(docLine).join('')}
          ${extraDocsFromRm && extraDocsFromRm.length ? `<h3>Chuyên viên RM yêu cầu bổ sung thêm</h3>
            ${extraDocsFromRm.map((d) => `<div class="kv"><div>${esc(d)}</div>${badge('Cần bổ sung', 'amber')}</div>`).join('')}` : ''}
        </div>
      </div>
      ${offers.length ? `<h3>Giấy tờ chuyên biệt theo phương án</h3>
        ${offers.map((o) => {
          const srcs = parseOfferSources(o);
          const items = [
            BASIS_DOCS[o.nguon_tai_san] || 'Phương án sử dụng vốn và chứng từ mục đích vay',
            'Phương án sử dụng vốn lưu động (theo Thông tư 39/2016/TT-NHNN)',
          ];
          if (o.ma_san_pham === 'P-VPB-OD-HDDT') items.push('Dữ liệu hóa đơn điện tử kết nối đối soát (Phụ lục A.6)');
          if (srcs.length) items.push(`Chứng từ gốc của nguồn thu trả nợ: ${srcs.map((s) => s.id).join(', ')}`);
          return `<details class="detail"><summary>${esc(o.ma_san_pham)} · ${esc(o.ten_san_pham || o.nha_cung_cap)}</summary>${bullet(items)}</details>`;
        }).join('')}` : ''}
    </section>`;
  }

  function renderAuditBlock(audit, isTest = false) {
    if (!audit) return '<p class="muted">Chưa có dữ liệu chấm chéo.</p>';
    const rows = audit.findings || [];
    const scores = audit.scores || [];
    return `<div class="audit ${isTest ? 'sim' : ''}">
      <div class="line">
        <h2>${isTest ? 'Bản thử lỗi trên bản sao · Không ghi đè hồ sơ thật' : 'Chấm chéo giữa 4 vai trò tác nhân'}</h2>
        ${badge(audit.passed ? 'Đạt kiểm tra' : 'Chặn phát hành', audit.passed ? 'ok' : 'amber')}
      </div>
      <p>Mỗi vai trò được hai vai trò độc lập khác đối soát công thức và bất biến an toàn. Chỉ một phép kiểm sai lệch cũng tự động chặn nút Duyệt.</p>
      <div class="scoregrid">
        ${scores.map((s) => `<article class="score ${s.score < 100 ? 'fail' : ''}">
          <b>${esc(s.role)}</b>
          <strong>${num(s.score, 1)}<small>/100</small></strong>
          <small>${s.passed}/${s.count} phép kiểm đạt</small>
        </article>`).join('')}
      </div>
      ${scores.map((s) => {
        const roleRows = rows.filter((r) => r.target === s.role).sort((a, b) => Number(a.passed) - Number(b.passed));
        const reviewers = [...new Set(roleRows.map((r) => r.reviewer))];
        return `<details class="detail" ${s.score < 100 ? 'open' : ''}>
          <summary>${esc(s.role)} · Được chấm bởi ${esc(reviewers.join(' và '))}</summary>
          ${roleRows.map((r) => `<div class="finding">
            <div class="line"><b>${esc(r.criterion)}</b>${badge(r.passed ? 'Đạt' : 'Sai lệch', r.passed ? 'ok' : 'amber')}</div>
            <small>${esc(r.reviewer)} kiểm tra · Nguồn: ${esc(r.evidence)}</small>
            <div>Kỳ vọng · <code>${esc(r.expected)}</code></div>
            <div>Ghi nhận · <code>${esc(r.observed)}</code></div>
            ${r.passed ? '' : '<p class="negative">Phát hiện sai lệch số học: hệ thống khóa phê duyệt và yêu cầu tính lại từ dữ liệu nguồn.</p>'}
          </div>`).join('')}
        </details>`;
      }).join('')}
    </div>`;
  }

  // ==================== BƯỚC 3 (SME): CHỜ DUYỆT & KẾT QUẢ TƯ VẤN ====================

  function renderSmeApprovedCustomerResult(snap, review) {
    const dv = snap.decision_view || {};
    const offers = snap.all_offers || snap.ranking || [];
    const code = (review.rm_edits && review.rm_edits.selected_code) || dv.selected || dv.reference || '';
    const pick = offers.find((o) => o.ma_san_pham === code);
    const cf = snap.cashflow || {};
    const fin = snap.sme_summary || {};
    const ra = snap.risk_appetite || { delta_risk: 0 };
    const taste = ra.delta_risk < 0 ? 'ưu tiên chi phí thấp' : ra.delta_risk > 0 ? 'ưu tiên nhận tiền nhanh' : 'cân bằng chi phí và tốc độ';
    const extraDocs = (review.rm_edits && review.rm_edits.docs) || [];
    const missDocs = (snap.documents || []).filter((x) => x.trang_thai === 'thieu').map((x) => x.ten_ho_so).concat(extraDocs);

    let offerCard = '';
    let whyList = [];
    if (pick) {
      const byCost = [...offers].sort((a, b) => Number(a.chi_phi_uoc_tinh_vnd) - Number(b.chi_phi_uoc_tinh_vnd)).findIndex((x) => x.ma_san_pham === pick.ma_san_pham) + 1;
      const srcs = parseOfferSources(pick);
      whyList = [
        `Đáp ứng ${pct(pick.ty_le_dap_ung)} nhu cầu vốn có đệm (${units(cf.nhu_cau_von_btc_vnd)}) của doanh nghiệp.`,
        `Tổng lãi và phí ước tính ${units(pick.chi_phi_uoc_tinh_vnd)} (${pct(pick.lai_suat_nam)}/năm, phí ${pct(pick.phi_pct)})${offers.length > 1 && byCost > 0 ? `, thấp thứ ${byCost}/${offers.length} phương án đủ điều kiện` : ''}.`,
        Number(pick.kip_tien_do)
          ? `Giải ngân dự kiến sớm nhất ${day(pick.ngay_giai_ngan_gia_dinh)}, kịp tiến độ thanh toán.`
          : `Giải ngân dự kiến ${day(pick.ngay_giai_ngan_gia_dinh)}, trễ hơn ngày chi bắt buộc ${day(fin.ngay_chi_trong_yeu)} — cần chuẩn bị nguồn cầu nối ngắn hạn.`,
        `Phù hợp với lựa chọn khẩu vị của doanh nghiệp: ${taste}.`,
      ];
      offerCard = `<div class="highlight">
        <small>${dv.selected ? 'Phương án được chuyên viên RM duyệt tư vấn' : 'Phương án tham khảo · Cần bổ sung thêm điều kiện'}</small>
        <h3>${esc(pick.ten_san_pham || pick.ma_san_pham)} · ${esc(pick.nha_cung_cap)}</h3>
        ${kv('Số tiền đề xuất xem xét', cash(pick.so_tien_tai_tro_vnd))}
        ${kv('Lãi và phí ước tính', cash(pick.chi_phi_uoc_tinh_vnd))}
        ${kv('Nhận tiền sớm nhất nếu được duyệt', day(pick.ngay_giai_ngan_gia_dinh))}
        ${kv('Hoàn trả dự kiến', day(pick.ngay_tra_no_tham_chieu))}
        ${kv('Yêu cầu bảo đảm', COLLATERAL_LABELS[pick.yeu_cau_tsbd] || pick.yeu_cau_tsbd || 'Theo điều kiện sản phẩm')}
        ${srcs.length ? kv('Nguồn thu dự kiến dùng trả nợ', srcs.map(sourceItemLabel).join('; ')) : ''}
        <p class="muted">${esc(rateSourceText(pick))}</p>
      </div>`;
    }

    const steps = [];
    if (missDocs.length) steps.push(`Chuẩn bị đầy đủ các chứng từ còn thiếu: ${[...new Set(missDocs)].join(', ')}.`);
    if (pick) {
      const srcs = parseOfferSources(pick);
      if (srcs.length) steps.push(`Chuẩn bị bản gốc chứng từ của khoản thu trả nợ: ${srcs.map((s) => s.id).join(', ')}.`);
      steps.push(dv.selected
        ? `Làm việc trực tiếp với chuyên viên RM (${review.rm_ho_ten || 'Ngân hàng'}) để nộp hồ sơ thẩm định chính thức cho gói ${pick.ma_san_pham}.`
        : `Sau khi bổ sung đủ điều kiện nguồn trả/chứng từ, trao đổi lại với chuyên viên RM để đánh giá lại gói ${pick.ma_san_pham}.`);
    } else {
      steps.push('Thực hiện các giải pháp cải thiện dòng tiền không vay mới bên phải trước khi mở lại phân tích.');
    }

    return `<div class="gridmain">
      <div class="stack">
        <section class="card result">
          <p class="eyebrow">Đã được chuyên viên ngân hàng kiểm tra · ${clock(review.decided_at)}</p>
          <h2 class="decision">${esc(dv.title || '')}</h2>
          <p>${esc(dv.reason || '')}</p>
          ${rmEditsNoticeHtml(review)}
          ${offerCard}
          ${whyList.length ? `<h3>Vì sao đề xuất phương án này</h3>${bullet(whyList)}` : ''}
          ${pick && Number(pick.stress_risk) ? '<p class="note amber">Lưu ý rủi ro: Trong kịch bản doanh thu giảm 5% / chi phí tăng 5% hoặc khách hàng trả chậm, số dư có thể bị âm. Doanh nghiệp nên chuẩn bị thêm hạn mức dự phòng.</p>' : ''}
        </section>

        <section class="card">
          <h2>Bước tiếp theo</h2>
          <ol class="steps">${steps.map((s) => `<li>${esc(s)}</li>`).join('')}</ol>
          <small>Kết quả này là bản tư vấn phương án vốn lưu động đã qua RM rà soát, không phải cam kết cấp tín dụng.</small>
        </section>
      </div>

      <div class="stack">
        <section class="card">
          <h2>Bài toán của doanh nghiệp</h2>
          ${kv('Cần thu xếp', units(cf.nhu_cau_von_btc_vnd))}
          ${kv('Mục đích sử dụng', snap.purpose_label || 'Vốn lưu động')}
          ${kv('Cần có vốn trước', fin.ngay_chi_trong_yeu ? day(fin.ngay_chi_trong_yeu) : `Tuần ${cf.tuan_am_dau_tien || 1}`)}
          ${kv('Thiếu hụt thực lớn nhất', `${units(cf.tham_hut_thuc_te_vnd)} · tuần ${cf.tuan_so_du_thap_nhat}`)}
          ${kv('Đệm an toàn đã cộng', units(cf.muc_an_toan_btc_vnd))}
          ${kv('Khẩu vị đã chọn', taste)}
        </section>
        ${(dv.actions && dv.actions.length) ? `<section class="card">
          <h2>Cải thiện dòng tiền không cần vay</h2>
          ${bullet(dv.actions)}
        </section>` : ''}
      </div>
    </div>
    ${renderSmeLabeledPackages(snap, review)}
    <details class="detail card sectiongap"><summary>Căn cứ và số liệu phân tích chi tiết</summary>${renderSummaryDetail(snap, false)}</details>`;
  }

  function renderSmeStep3() {
    const tables = (state.bundle && state.bundle.tables) || {};
    const prof = tables.sme_profile || {};
    const fin = tables.financial_assessment || {};
    const rev = state.review || { status: 'cho_rm_duyet' };
    const snap = state.snapshot;
    const st = rev.status;

    if (st === 'rm_da_duyet' && snap) {
      const extraDocs = (rev.rm_edits && rev.rm_edits.docs) || [];
      let body = '';
      if (state.panel === 'summary') body = renderSmeApprovedCustomerResult(snap, rev);
      else if (state.panel === 'compare') body = renderComparisonsTab(snap, false);
      else if (state.panel === 'docs') body = renderDocumentsTab(snap, false, extraDocs);

      return `${pageHead('Kết quả tư vấn', state.smeId, fin.pham_vi_tu_van, prof.nganh || prof.ten_doanh_nghiep, state.purpose, 3)}
        <div class="line toolbar">
          <div class="tabs">
            ${Object.entries({ summary: 'Kết quả', compare: 'So sánh', docs: 'Chứng từ' }).map(([k, lbl]) =>
              `<button type="button" data-panel="${k}" aria-pressed="${state.panel === k}">${esc(lbl)}</button>`
            ).join('')}
          </div>
          <div class="row">
            <button type="button" class="btn linebtn small" data-act="print">In mục này</button>
            <button type="button" class="btn linebtn small" data-act="download-json">Tải JSON</button>
          </div>
        </div>
        <div class="note approved">Nội dung tư vấn đã được chuyên viên ${esc(rev.rm_ho_ten || 'RM')} duyệt lúc ${clock(rev.decided_at)}. Đây không phải quyết định phê duyệt cấp tín dụng.</div>
        ${body}
        <button type="button" class="btn linebtn sectiongap" data-act="reopen-analysis">Phân tích lại với trọng số / dữ liệu mới</button>
        ${traceHtml(state.events, state.smeId)}`;
    }

    // Trạng thái: cho_rm_duyet | can_bo_sung_ho_so | rm_tu_choi
    const isReturned = st === 'can_bo_sung_ho_so';
    const isRejected = st === 'rm_tu_choi';
    const need = Number((snap && snap.nhu_cau_von_vnd) || (state.forecast && state.forecast.summary && state.forecast.summary.nhu_cau_von_btc_vnd) || 0);
    const ra = (snap && snap.risk_appetite) || state.riskAppetite;
    const req = rev.requested;

    const reqFormHtml = (!isReturned && !isRejected && need > 0) ? `
      <details class="detail" ${req ? 'open' : ''}>
        <summary>Điều chỉnh số tiền đề nghị thấp hơn nhu cầu dự báo</summary>
        <form id="request-amount-form">
          <p class="muted">Nhu cầu ${cash(need)} được tính tự động từ dự báo dòng tiền 26 tuần. Anh/Chị có thể đề nghị mức vay thấp hơn (ví dụ đã tự thu xếp được một phần vốn chủ). Chuyên viên RM sẽ thấy đề nghị này khi duyệt.</p>
          <label for="r-amount">Số tiền đề nghị (đồng)</label>
          <input id="r-amount" type="number" min="1" max="${need}" step="1000" value="${req ? req.amount : need}" required>
          <label for="r-note">Lý do điều chỉnh</label>
          <textarea id="r-note" rows="2" maxlength="300" placeholder="Ví dụ: Doanh nghiệp đã thu hồi được 500 triệu công nợ..." required>${esc(req ? req.note : '')}</textarea>
          <button class="btn linebtn small sectiongap" type="submit">${req ? 'Cập nhật đề nghị' : 'Gửi đề nghị cho RM'}</button>
          ${req ? `<small>Đã gửi lúc ${clock(req.at)}: ${cash(req.amount)}.</small>` : ''}
        </form>
      </details>` : '';

    return `${pageHead(
      isRejected ? 'Chưa có khuyến nghị vay' : isReturned ? 'Cần bổ sung thông tin hồ sơ' : 'Chờ chuyên viên RM duyệt',
      state.smeId, fin.pham_vi_tu_van, prof.nganh || prof.ten_doanh_nghiep, state.purpose, 3
    )}
      <div class="gridmain weightsgrid">
        <section class="card">
          <p class="eyebrow">Hồ sơ tư vấn · Mã ${esc(state.smeId)}</p>
          <h2>${isRejected ? 'Chuyên viên RM đã từ chối phương án này' : isReturned ? 'Chuyên viên RM đề nghị bổ sung hồ sơ' : 'Đã hoàn tất chấm chéo & gửi chuyên viên RM'}</h2>
          <p>${
            isRejected
              ? 'Dựa trên kết quả thẩm định sơ bộ, chuyên viên chưa khuyến nghị vay với cấu trúc hiện tại.'
              : isReturned
                ? 'Hồ sơ cần cập nhật hoặc bổ sung thêm chứng từ/số liệu trước khi phát hành khuyến nghị chính thức.'
                : 'Hệ thống đang tự động kiểm tra trạng thái phản hồi của chuyên viên RM mỗi 5 giây. Bạn có thể xem trước danh sách gói vay tạm thời bên dưới.'
          }</p>
          ${rev.ghi_chu_gui_sme ? `<div class="note ${isRejected ? 'amber' : ''}"><b>Ý kiến của chuyên viên (${esc(rev.rm_ho_ten || 'RM')}):</b><br>${esc(rev.ghi_chu_gui_sme)}</div>` : ''}
          ${kv('Nhu cầu vốn có đệm', cash(need))}
          ${ra ? kv('Trọng số đã xác nhận', `${allocationArr(ra).join(' / ')} %`) : ''}
          ${reqFormHtml}
          <div class="row" style="margin-top:18px">
            <button type="button" class="btn linebtn" data-act="reopen-analysis">← Quay lại chỉnh trọng số / Phân tích lại</button>
            ${isReturned ? '<button type="button" class="btn primary" data-act="open-profile-modal">Cập nhật bổ sung hồ sơ</button>' : ''}
          </div>
        </section>

        <form id="quick-rm-unlock" class="card">
          <p class="eyebrow">Chuyển vai nhanh (Demo)</p>
          <h2>Mở Cổng Chuyên viên RM</h2>
          <p>Nhập mã minh họa <span class="democode">DEMO2026</span> (hoặc mật khẩu <code>demo123</code> của tài khoản <code>rm01</code>) để chuyển sang góc nhìn của RM và duyệt ngay hồ sơ <b>${esc(state.smeId)}</b>.</p>
          <label for="quick-rm-pw">Mã mở nhanh RM</label>
          <input id="quick-rm-pw" type="password" value="DEMO2026" required autocomplete="off">
          <button class="btn primary wide" type="submit">Mở bản nháp ở Cổng RM →</button>
        </form>
      </div>
      ${renderSmeLabeledPackages(snap, rev)}
      ${traceHtml(state.events, state.smeId)}`;
  }

  // ==================== CỔNG CHUYÊN VIÊN NGÂN HÀNG (RM PORTAL) ====================

  function initRmEditDefaults(snap) {
    const dv = (snap && snap.decision_view) || {};
    const offers = (snap && (snap.all_offers || snap.ranking)) || [];
    const baseCode = dv.selected || '';
    const pick = offers.find((o) => o.ma_san_pham === baseCode);
    return {
      title: dv.title || '',
      reason: dv.reason || '',
      code: baseCode,
      amount: pick ? Number(pick.so_tien_tai_tro_vnd) : 0,
      docs: [],
      note: '',
      why: '',
      open: false,
    };
  }

  function renderRmQuickSummary(rv) {
    const snap = rv.snapshot || {};
    const cf = snap.cashflow || {};
    const fin = snap.sme_summary || {};
    const cred = snap.ho_so_tin_dung || {};
    const prof = snap.sme_profile || {};
    const ra = snap.risk_appetite || { delta_risk: 0 };
    const dv = snap.decision_view || {};
    const offers = snap.all_offers || snap.ranking || [];
    const refCode = dv.selected || dv.reference || (offers[0] && offers[0].ma_san_pham) || '';
    const pick = offers.find((o) => o.ma_san_pham === refCode);
    const docs = snap.documents || [];
    const missDocs = docs.filter((x) => x.trang_thai === 'thieu');
    const cross = snap.cross_audit || { passed: true };

    const dl = Number(ra.delta_risk || 0);
    const taste = dl < 0 ? 'ưu tiên chi phí thấp' : dl > 0 ? 'ưu tiên nhận tiền nhanh' : 'cân bằng chi phí và tốc độ';
    const needVal = Number(cf.nhu_cau_von_btc_vnd || 0);
    const needText = needVal > 0
      ? `Cần ${units(needVal)} để ${(snap.purpose_label || 'bổ sung vốn lưu động').toLowerCase()} ${fin.ngay_chi_trong_yeu ? `trước ${day(fin.ngay_chi_trong_yeu)}` : `từ tuần ${cf.tuan_am_dau_tien || 1}`} (tiền đầu kỳ ${units(cf.tien_kha_dung_dau_ky_vnd)}, đáy tuần ${cf.tuan_so_du_thap_nhat} ở mức ${units(cf.so_du_thap_nhat_vnd)}, tự xoay ${fin.so_ngay_co_the_tu_xoay ?? 0} ngày). Khẩu vị: ${taste} (Δ ${sign(dl)}).${rv.requested ? ` Doanh nghiệp đề nghị hạ mức vay xuống ${cash(rv.requested.amount)} (“${rv.requested.note}”).` : ''}`
      : 'Dự báo 26 tuần không phát sinh tuần thiếu tiền hay thủng mức đệm an toàn.';

    const margin = Number(fin.loi_nhuan_gop_pct || 0);
    const opexRatio = Number(fin.chi_phi_van_hanh_tren_doanh_thu || 0);
    const debtNow = Number(cred.du_no_hien_huu_vnd || 0);
    const debtAfter = debtNow + (pick ? Number(pick.so_tien_tai_tro_vnd) : 0);
    const gp12 = Number(fin.doanh_thu_12_thang_vnd || 0) * margin;
    const lev = gp12 > 0 ? debtAfter / gp12 : 0;
    const baseText = `CIC nhóm ${cred.nhom_no_cic ?? '—'}${Number(cred.no_qua_han) ? ', đang có nợ quá hạn' : ', không có nợ quá hạn'}. Biên gộp ${pct(margin)} so với OPEX/doanh thu ${pct(opexRatio)}: ${(margin - opexRatio) >= 0.005 ? 'lõi vận hành có thặng dư' : 'biên gộp không bù đủ chi phí vận hành'}. Dư nợ hiện tại ${units(debtNow)}${pick ? `, sau tài trợ khoảng ${units(debtAfter)}` : ''} (${gp12 > 0 ? `${num(lev * 100, 0)}% lợi nhuận gộp năm — ${lev >= 0.5 ? 'áp lực nợ cao' : lev >= 0.25 ? 'áp lực nợ trung bình' : 'áp lực nợ thấp'}` : 'chưa tính tỷ lệ đòn bẩy'}).`;

    const blockers = pick ? humanBlockers(pick.safety_blockers) : [];
    const stateParts = [
      `Chấm chéo ${cross.passed ? 'đạt 100%' : 'BỊ CHẶN'}`,
      `Hệ thống: ${dv.title || snap.ket_luan_an_toan}${refCode ? ` (tham chiếu ${refCode}${pick ? ` · ${units(pick.so_tien_tai_tro_vnd)}` : ''})` : ''}`,
      blockers.length ? `${blockers.length} điều kiện an toàn cần xử lý` : '',
      pick && Number(pick.stress_risk) ? 'số dư âm khi stress' : '',
      `thiếu ${missDocs.length}/${docs.length} giấy tờ chung`,
    ].filter(Boolean).join(' · ') + '.';

    const todos = [];
    if (!cross.passed) todos.push('Mở tab Chấm chéo: phát hiện sai lệch số học, chỉ được Trả lại hoặc Từ chối.');
    if (snap.thieu_hut_co_cau) todos.push('Trao đổi với doanh nghiệp về tái cơ cấu chi phí vận hành; không dùng vay ngắn hạn bù lỗ cơ cấu.');
    blockers.slice(0, 2).forEach((b) => todos.push(b));
    if (pick && Number(pick.stress_risk)) todos.push('Kiểm tra lịch thu thực tế của khách hàng vì kịch bản stress làm dòng tiền sau vay bị âm.');
    if (missDocs.length) todos.push(`Yêu cầu doanh nghiệp bổ sung: ${missDocs.map((m) => m.ten_ho_so).join(', ')}.`);
    if (rv.requested) todos.push(`Xem xét đề nghị giảm số tiền vay của doanh nghiệp xuống ${cash(rv.requested.amount)}.`);
    if (!todos.length) todos.push('Đối chiếu chứng từ nguồn trả gốc và duyệt nguyên bản hoặc điều chỉnh số tiền nếu cần.');

    const qRow = (k, htmlVal) => `<div class="qrow"><b>${esc(k)}</b><div>${htmlVal}</div></div>`;
    return `<section class="card quick">
      <p class="eyebrow">Tóm tắt nhanh · Chỉ hiển thị cho RM</p>
      <h2>${esc(snap.ten_doanh_nghiep || rv.sme_id)} <span class="muted">(${esc(rv.sme_id)} · ${esc(prof.nganh || prof.ma_nganh || '')} · ${fin.pham_vi_tu_van === 'chi_vpbank' ? 'Chỉ VPBank' : 'Toàn thị trường'})</span></h2>
      ${qRow('Nhu cầu & Khẩu vị', esc(needText))}
      ${qRow('Đánh giá nền', esc(baseText))}
      ${qRow('Trạng thái', esc(stateParts))}
      ${qRow('RM cần làm ngay', `<ol>${todos.slice(0, 4).map((t) => `<li>${esc(t)}</li>`).join('')}</ol>`)}
    </section>`;
  }

  function renderRmDecisionBox(rv) {
    const snap = rv.snapshot || {};
    const offers = snap.all_offers || snap.ranking || [];
    const cross = snap.cross_audit || { passed: true };
    const returnReasons = (state.meta && state.meta.return_reasons) || {};
    const rejectReasons = (state.meta && state.meta.reject_reasons) || {};

    if (rv.status !== 'cho_rm_duyet') {
      const [stTxt, stCls] = REVIEW_BADGE[rv.status] || [rv.status, ''];
      return `<section class="card sectiongap">
        <div class="line">
          <h2>Kết quả quyết định của RM</h2>
          ${badge(stTxt, stCls)}
        </div>
        <p class="muted">Xử lý bởi <b>${esc(rv.rm_ho_ten || rv.rm_username)}</b> lúc ${clock(rv.decided_at)}.</p>
        ${rv.rm_edits && rv.rm_edits.changes ? `<div class="note"><b>Các điều chỉnh đã áp dụng:</b>${bullet(rv.rm_edits.changes)}</div>` : ''}
        ${rv.ghi_chu_gui_sme ? `<div class="note"><b>Ghi chú gửi doanh nghiệp:</b><br>${esc(rv.ghi_chu_gui_sme)}</div>` : ''}
        ${rv.ghi_chu_noi_bo ? `<div class="note amber"><b>Ghi chú nội bộ (chỉ RM thấy):</b><br>${esc(rv.ghi_chu_noi_bo)}</div>` : ''}
      </section>`;
    }

    if (!state.rmEdit) state.rmEdit = initRmEditDefaults(snap);
    const e = state.rmEdit;
    const pickedOffer = offers.find((o) => o.ma_san_pham === e.code);

    return `<section class="card sectiongap">
      <div class="line">
        <h2>Quyết định của chuyên viên RM</h2>
        ${badge(cross.passed ? 'Chấm chéo đạt' : 'Chấm chéo bị chặn', cross.passed ? 'ok' : 'amber')}
      </div>
      <p>RM chịu trách nhiệm rà soát nội dung gửi doanh nghiệp với 4 lựa chọn: duyệt nguyên bản, chỉnh sửa rồi duyệt, trả lại yêu cầu bổ sung, hoặc từ chối.</p>

      <form id="rm-approve-form" class="rmbox">
        <h3>1. Duyệt phương án tư vấn</h3>
        <details class="detail" id="editbox" ${e.open ? 'open' : ''}>
          <summary>Chỉnh sửa nội dung / số tiền trước khi duyệt (tùy chọn)</summary>
          <p class="muted">Chỉ chọn được trong ${offers.length} sản phẩm đạt Phụ lục A và số tiền không vượt trần hệ thống tính. Lãi &amp; phí sẽ tự động tính lại theo công thức chuẩn.</p>
          <label for="e-title">Tiêu đề kết luận gửi doanh nghiệp</label>
          <input id="e-title" maxlength="160" value="${esc(e.title)}">
          <label for="e-reason">Lý do kết luận</label>
          <textarea id="e-reason" rows="2" maxlength="600">${esc(e.reason)}</textarea>
          <div class="twocol">
            <div>
              <label for="e-code">Phương án sản phẩm đề xuất</label>
              <select id="e-code">
                <option value="">Không đề xuất sản phẩm vay</option>
                ${offers.map((x) => `<option value="${esc(x.ma_san_pham)}" ${x.ma_san_pham === e.code ? 'selected' : ''}>${esc(x.ma_san_pham)} · ${esc(x.nha_cung_cap)} (tối đa ${units(x.so_tien_tai_tro_vnd)})</option>`).join('')}
              </select>
            </div>
            <div>
              <label for="e-amount">Số tiền đề xuất (đồng)</label>
              <input id="e-amount" type="number" min="0" step="1000" value="${pickedOffer ? e.amount : ''}" ${pickedOffer ? `max="${pickedOffer.so_tien_tai_tro_vnd}"` : 'disabled'}>
              ${rv.requested ? `<small>Doanh nghiệp đang đề nghị: <b>${cash(rv.requested.amount)}</b> (${esc(rv.requested.note)})</small>` : ''}
              <small id="e-cost-preview"></small>
            </div>
          </div>
          <label for="e-docs">Chứng từ yêu cầu bổ sung thêm (mỗi dòng một chứng từ)</label>
          <textarea id="e-docs" rows="3" maxlength="800" placeholder="Có thể bấm nút 'Yêu cầu khách bổ sung' ở tab Chứng từ...">${esc((e.docs || []).join('\n'))}</textarea>
          <label for="e-why">Lý do chỉnh sửa nội bộ (bắt buộc nếu đổi kết luận, sản phẩm hoặc số tiền — SME không thấy)</label>
          <input id="e-why" maxlength="300" value="${esc(e.why)}" placeholder="Ví dụ: Điều chỉnh giảm số tiền theo đề nghị và nguồn thu thực tế của khách hàng">
        </details>

        <label for="rm-note-sme">Lời nhắn / ghi chú gửi doanh nghiệp</label>
        <textarea id="rm-note-sme" rows="2" maxlength="1000" placeholder="Ví dụ: Đề nghị chuẩn bị bản gốc hóa đơn và sao kê...">${esc(e.note)}</textarea>
        <div class="chips" style="margin-top:8px">
          <button type="button" class="chip" data-rmtpl="duyet">Mẫu: dặn chuẩn bị chứng từ</button>
          <button type="button" class="chip" data-rmtpl="bo_sung">Mẫu: yêu cầu bổ sung</button>
          <button type="button" class="chip" data-rmtpl="tu_choi">Mẫu: giải thích từ chối</button>
        </div>

        <label for="rm-note-internal">Ghi chú thẩm định nội bộ (chỉ lưu cho RM)</label>
        <textarea id="rm-note-internal" rows="2" maxlength="1000" placeholder="Ghi chú nội bộ ngân hàng..."></textarea>

        <p class="note" id="e-edit-summary">Chưa có thay đổi so với đề xuất gốc của hệ thống.</p>
        <label class="tick" style="margin-top:12px">
          <input id="rm-checked" type="checkbox" required>
          <span>Tôi xác nhận đã kiểm tra bằng chứng nguồn trả, rủi ro stress và nội dung tư vấn trước khi gửi doanh nghiệp.</span>
        </label>
        <button class="btn primary wide" id="rm-approve-btn" type="submit" ${cross.passed ? '' : 'disabled'}>Duyệt và gửi doanh nghiệp</button>
      </form>

      <div class="twocol" style="margin-top:16px">
        <div class="rmbox">
          <h3>2. Trả lại yêu cầu bổ sung</h3>
          <p class="muted">Doanh nghiệp nhận yêu cầu bổ sung để cập nhật hồ sơ và gửi lại.</p>
          <label for="rm-return-reason">Nhóm lý do trả lại</label>
          <select id="rm-return-reason">${optionList(returnReasons, 'source')}</select>
          <button type="button" class="btn linebtn wide" data-act="rm-return">Trả lại để bổ sung</button>
        </div>
        <div class="rmbox">
          <h3>3. Từ chối phương án</h3>
          <p class="muted">Kết thúc bản đề xuất này kèm lý do gửi doanh nghiệp (nhập ở ô Lời nhắn phía trên hoặc bên dưới).</p>
          <label for="rm-reject-reason">Nhóm lý do từ chối</label>
          <select id="rm-reject-reason">${optionList(rejectReasons, 'risk')}</select>
          <label for="rm-reject-note">Ghi chú từ chối gửi doanh nghiệp *</label>
          <textarea id="rm-reject-note" rows="2" maxlength="500" placeholder="Nhập lý do cụ thể gửi doanh nghiệp..."></textarea>
          <button type="button" class="btn linebtn wide danger" data-act="rm-reject">Từ chối hồ sơ</button>
        </div>
      </div>
    </section>`;
  }

  // ==================== CHATBOT NGHIỆP VỤ & WHAT-IF CHO RM (GIỮ TỪ UI CŨ) ====================

  function formatRmChatMarkdown(text) {
    const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    const out = [];
    let inList = false;
    String(text || '').split('\n').forEach((line) => {
      if (/^\s*- /.test(line)) {
        if (!inList) { out.push('<ul>'); inList = true; }
        out.push(`<li>${inline(line.replace(/^\s*- /, ''))}</li>`);
      } else {
        if (inList) { out.push('</ul>'); inList = false; }
        out.push(line.trim() ? `<div>${inline(line)}</div>` : '<div style="height:5px"></div>');
      }
    });
    if (inList) out.push('</ul>');
    return out.join('');
  }

  function renderRmChatbotPanel() {
    return `<section class="card rm-chatcard">
      <div class="line">
        <div>
          <p class="eyebrow">Trợ lý AI &amp; Engine giả định (What-If)</p>
          <h2>Trợ lý nghiệp vụ cho RM</h2>
        </div>
        ${badge('Hỗ trợ FAQ · AI Skill · What-If')}
      </div>
      <p class="muted">Hỏi nhanh về nguyên nhân xếp hạng, quy tắc loại R01–R10, nguồn trả nợ hoặc gõ câu giả định (ví dụ: <i>“Giả sử doanh nghiệp có thêm TSBĐ bất động sản 3 tỷ thì sao?”</i>, <i>“Nếu thu giảm 10% thì nhu cầu vốn tăng bao nhiêu?”</i>).</p>
      <div class="chips" style="margin-top:10px">
        ${state.rmSuggestions.map((s) => `<button type="button" class="chip" data-rmq="${esc(s.cau_hoi)}">${esc(s.cau_hoi)}</button>`).join('')}
      </div>
      <div class="rm-chatlog" id="rm-chat-log">
        ${state.rmChat.length ? state.rmChat.map((m, idx) => `
          <div class="rm-cmsg ${m.role === 'user' ? 'user' : 'bot'}">
            ${m.html}
            ${m.draftNote ? `<div style="margin-top:8px"><button type="button" class="chip" data-insert-note="${idx}">Chèn vào lời nhắn gửi doanh nghiệp</button></div>` : ''}
          </div>
        `).join('') : '<p class="muted" style="margin:6px">Chọn một câu hỏi gợi ý phía trên hoặc nhập câu hỏi bất kỳ về hồ sơ đang mở.</p>'}
      </div>
      <form id="rm-chat-form" class="rm-chatbar">
        <textarea id="rm-chat-input" rows="2" maxlength="1000" placeholder="Hỏi về xếp hạng, điều kiện bị loại, dòng tiền, hoặc thử kịch bản giả định (What-If)..." ${state.rmChatSending ? 'disabled' : ''}></textarea>
        <button class="btn primary" type="submit" ${state.rmChatSending ? 'disabled' : ''}>${state.rmChatSending ? 'Đang xử lý…' : 'Gửi câu hỏi'}</button>
      </form>
    </section>`;
  }

  function renderRmPortal() {
    const queue = state.rmQueue || [];
    const rv = state.rmCase;

    const headerBar = `<div class="rm-headerbar">
      <div>
        <p class="eyebrow" style="margin:0">Cổng Chuyên viên Ngân hàng (RM)</p>
        <h2 style="margin-top:2px">${esc((state.rmUser && state.rmUser.ho_ten) || 'Chuyên viên RM')} <span class="muted" style="display:inline;font-weight:400">(${esc((state.rmUser && state.rmUser.username) || '')})</span></h2>
      </div>
      <div class="row">
        <select id="rm-status-filter" style="width:auto;min-height:36px;padding:6px 12px">
          <option value="" ${state.rmFilter === '' ? 'selected' : ''}>Tất cả trạng thái</option>
          <option value="cho_rm_duyet" ${state.rmFilter === 'cho_rm_duyet' ? 'selected' : ''}>Chờ duyệt</option>
          <option value="rm_da_duyet" ${state.rmFilter === 'rm_da_duyet' ? 'selected' : ''}>Đã duyệt</option>
          <option value="can_bo_sung_ho_so" ${state.rmFilter === 'can_bo_sung_ho_so' ? 'selected' : ''}>Yêu cầu bổ sung</option>
          <option value="rm_tu_choi" ${state.rmFilter === 'rm_tu_choi' ? 'selected' : ''}>Đã từ chối</option>
        </select>
        <button type="button" class="btn linebtn small" data-act="rm-refresh">Tải lại danh sách</button>
        ${state.savedSmeToken ? '<button type="button" class="btn linebtn small" data-act="rm-back-to-sme">← Quay lại màn hình Doanh nghiệp</button>' : ''}
      </div>
    </div>`;

    const queueStrip = queue.length
      ? `<div class="rm-qstrip">
          ${queue.map((it) => {
            const [stTxt, stCls] = REVIEW_BADGE[it.status] || [it.status, ''];
            return `<button type="button" class="rm-qcard ${state.rmSelectedSme === it.sme_id ? 'active' : ''}" data-rmsme="${esc(it.sme_id)}">
              <strong>${esc(it.sme_id)} · ${esc(it.ten_doanh_nghiep)}</strong>
              <small>Gửi: ${clock(it.submitted_at)}</small>
              ${badge(stTxt, stCls)}
            </button>`;
          }).join('')}
        </div>`
      : '<section class="card"><p>Hiện chưa có hồ sơ nào trong hàng đợi ứng với bộ lọc này.</p></section>';

    if (!rv || !rv.snapshot) {
      return `${headerBar}${queueStrip}`;
    }

    const snap = rv.snapshot;
    const tabs = { summary: 'Kết luận', compare: 'So sánh', docs: 'Chứng từ', audit: 'Chấm chéo' };
    const extraDocs = (rv.rm_edits && rv.rm_edits.docs) || [];
    let tabBody = '';
    if (state.panel === 'summary') {
      tabBody = renderRmQuickSummary(rv) + renderSummaryDetail(snap, true);
    } else if (state.panel === 'compare') {
      tabBody = renderComparisonsTab(snap, true);
    } else if (state.panel === 'docs') {
      tabBody = renderDocumentsTab(snap, true, extraDocs);
    } else if (state.panel === 'audit') {
      tabBody = `<section class="card">
        ${renderAuditBlock(snap.cross_audit, false)}
        <div class="testbar">
          <h3>Thử lỗi trên bản sao (Kiểm chứng cơ chế chặn phát hành)</h3>
          <p>Tiêm thử một sai lệch nhỏ vào bản sao trên bộ nhớ (không làm thay đổi dữ liệu thật trong SQLite) để kiểm chứng lưới chấm chéo 4 vai trò:</p>
          <div class="row">
            <button type="button" class="btn linebtn small" data-audit-test="balance">Thử lỗi: Sai đáy dòng tiền 1 đồng</button>
            <button type="button" class="btn linebtn small" data-audit-test="weight">Thử lỗi: Tăng trọng số sai 1 điểm %</button>
          </div>
          <div id="rm-audit-test-box">${state.rmAuditTest ? renderAuditBlock(state.rmAuditTest, true) : ''}</div>
        </div>
      </section>`;
    }

    return `${headerBar}
      ${queueStrip}
      <div class="line toolbar" style="margin-top:10px">
        <div class="tabs">
          ${Object.entries(tabs).map(([k, lbl]) =>
            `<button type="button" data-panel="${k}" aria-pressed="${state.panel === k}">${esc(lbl)}</button>`
          ).join('')}
        </div>
        <div class="row">
          ${badge(`Hồ sơ ${rv.sme_id}`, 'amber')}
          ${badge((REVIEW_BADGE[rv.status] && REVIEW_BADGE[rv.status][0]) || rv.status, (REVIEW_BADGE[rv.status] && REVIEW_BADGE[rv.status][1]) || '')}
        </div>
      </div>
      ${tabBody}
      ${renderRmDecisionBox(rv)}
      ${renderRmChatbotPanel()}
      ${traceHtml(rv.events || [], rv.sme_id)}`;
  }

  // ==================== LIVE PREVIEW CHỈNH SỬA CỦA RM ====================

  function syncRmEditPreview(changedEl) {
    if (state.role !== 'rm' || !state.rmCase || state.rmCase.status !== 'cho_rm_duyet') return;
    if (!el('e-title')) return;
    const snap = state.rmCase.snapshot || {};
    const offers = snap.all_offers || snap.ranking || [];
    const dv = snap.decision_view || {};

    if (changedEl && changedEl.id === 'e-code') {
      const picked = offers.find((o) => o.ma_san_pham === changedEl.value);
      el('e-amount').disabled = !picked;
      el('e-amount').value = picked ? picked.so_tien_tai_tro_vnd : '';
      if (picked) el('e-amount').max = picked.so_tien_tai_tro_vnd;
    }

    state.rmEdit = {
      title: el('e-title').value.trim(),
      reason: el('e-reason').value.trim(),
      code: el('e-code').value,
      amount: Math.round(Number(el('e-amount').value) || 0),
      docs: el('e-docs').value.split('\n').map((s) => s.trim()).filter(Boolean).slice(0, 12),
      note: el('rm-note-sme').value.trim(),
      why: el('e-why').value.trim(),
      open: el('editbox').open,
    };

    const e = state.rmEdit;
    const picked = offers.find((o) => o.ma_san_pham === e.code);
    const costPreviewEl = el('e-cost-preview');
    if (costPreviewEl) {
      if (picked) {
        const rate = Number(picked.lai_suat_nam || 0);
        const feePct = Number(picked.phi_pct || 0);
        const daysUse = Number(picked.so_ngay_su_dung_von || 0);
        const estCost = Math.round((e.amount || 0) * (rate * daysUse / 365 + feePct));
        costPreviewEl.textContent = `Tối đa ${cash(picked.so_tien_tai_tro_vnd)}. Lãi + phí ước tính lại: ${cash(estCost)} (${pct(rate)}/năm × ${daysUse}/365 + phí ${pct(feePct)}).`;
      } else {
        costPreviewEl.textContent = 'Không chọn sản phẩm vay.';
      }
    }

    const changes = [];
    let major = false;
    let err = '';
    if (e.title && e.title !== (dv.title || '')) { changes.push('Sửa tiêu đề kết luận'); major = true; }
    if (e.reason && e.reason !== (dv.reason || '')) { changes.push('Sửa lý do kết luận'); major = true; }
    if (e.code !== (dv.selected || '')) { changes.push(`Đổi sản phẩm sang ${e.code || 'không vay'}`); major = true; }
    if (picked && e.amount !== Number(picked.so_tien_tai_tro_vnd)) {
      if (e.amount <= 0 || e.amount > Number(picked.so_tien_tai_tro_vnd)) {
        err = `Số tiền phải lớn hơn 0 và không vượt ${cash(picked.so_tien_tai_tro_vnd)}.`;
      } else {
        changes.push(`Điều chỉnh số tiền thành ${cash(e.amount)}`);
        major = true;
      }
    }
    if (e.docs.length) changes.push(`Yêu cầu thêm ${e.docs.length} chứng từ`);
    if (e.note) changes.push('Kèm lời nhắn gửi doanh nghiệp');

    const sumEl = el('e-edit-summary');
    const btnEl = el('rm-approve-btn');
    if (sumEl) {
      const needWhy = major && !e.why;
      sumEl.className = `note${err || needWhy ? ' amber' : ''}`;
      sumEl.textContent = err
        ? err
        : !changes.length
          ? 'Chưa có thay đổi: Duyệt sẽ gửi nguyên bản đề xuất của hệ thống.'
          : `Sẽ duyệt bản đã chỉnh (${changes.join(' · ')}).${needWhy ? ' Cần nhập Lý do chỉnh sửa nội bộ.' : ''}`;
    }
    if (btnEl) {
      btnEl.textContent = changes.length ? 'Duyệt bản đã chỉnh & gửi doanh nghiệp' : 'Duyệt nguyên bản & gửi doanh nghiệp';
    }
  }

  // ==================== MODAL CẬP NHẬT DỮ LIỆU HỒ SƠ SME (6 BẢNG) ====================

  function openProfileEditor() {
    if (!state.bundle) return;
    renderProfileEditorModal();
    el('profileModal').showModal();
  }

  function renderProfileEditorModal() {
    if (!state.bundle) return;
    const t = state.bundle.tables || {};
    const prof = t.sme_profile || {};
    const fin = t.financial_assessment || {};
    const cred = t.credit_collateral || {};
    const docs = t.credit_file_items || [];
    const tabs = [
      ['profile', '1. Pháp lý'],
      ['financial', '2. Tài chính'],
      ['credit', '3. Tín dụng & TSBĐ'],
      ['weekly', '4. Dòng tiền 26 tuần'],
      ['docs', '5. Giấy tờ'],
    ];
    el('profileEditTabs').innerHTML = tabs.map(([k, lbl]) =>
      `<button type="button" data-ptab="${k}" aria-pressed="${state.profileTab === k}">${esc(lbl)}</button>`
    ).join('');

    let html = '';
    if (state.profileTab === 'profile') {
      const lhOpts = ((state.meta && state.meta.loai_hinh_options) || []).map((x) => `<option value="${esc(x)}" ${prof.loai_hinh === x ? 'selected' : ''}>${esc(x)}</option>`).join('');
      const secOpts = ((state.meta && state.meta.sectors) || []).map((s) => `<option value="${esc(s.value)}" ${prof.ma_nganh === s.value ? 'selected' : ''}>${esc(s.label)}</option>`).join('');
      html = `<form id="modal-form-profile">
        <div class="grid2">
          <div><label>Tên doanh nghiệp *</label><input name="ten_doanh_nghiep" value="${esc(prof.ten_doanh_nghiep || '')}" required></div>
          <div><label>Mã số thuế</label><input name="ma_so_thue_gia_lap" value="${esc(prof.ma_so_thue_gia_lap || '')}"></div>
        </div>
        <div class="grid3">
          <div><label>Loại hình *</label><select name="loai_hinh" required><option value="">-- Chọn --</option>${lhOpts}</select></div>
          <div><label>Ngành nghề *</label><select name="ma_nganh" required><option value="">-- Chọn --</option>${secOpts}</select></div>
          <div><label>Tỉnh / Thành</label><input name="tinh_thanh" value="${esc(prof.tinh_thanh || '')}"></div>
        </div>
        <div class="grid3">
          <div><label>Số năm hoạt động *</label><input type="number" name="so_nam_hoat_dong" min="0" value="${esc(prof.so_nam_hoat_dong ?? 3)}" required></div>
          <div><label>Số tháng hoạt động *</label><input type="number" name="so_thang_hoat_dong" min="0" value="${esc(prof.so_thang_hoat_dong ?? 36)}" required></div>
          <div><label>Hóa đơn điện tử *</label><select name="co_hoa_don_dien_tu"><option value="1" ${Number(prof.co_hoa_don_dien_tu) === 1 ? 'selected' : ''}>Có sử dụng (1)</option><option value="0" ${Number(prof.co_hoa_don_dien_tu) === 0 ? 'selected' : ''}>Chưa sử dụng (0)</option></select></div>
        </div>
        <button class="btn primary sectiongap" type="submit">Lưu Hồ sơ pháp lý</button>
      </form>`;
    } else if (state.profileTab === 'financial') {
      html = `<form id="modal-form-financial">
        <div class="grid2">
          <div><label>Ngày đánh giá *</label><input type="date" name="ngay_danh_gia" value="${esc(fin.ngay_danh_gia || '2026-12-03')}" required></div>
          <div><label>Phạm vi tư vấn *</label><select name="pham_vi_tu_van"><option value="thi_truong" ${fin.pham_vi_tu_van !== 'chi_vpbank' ? 'selected' : ''}>Toàn thị trường</option><option value="chi_vpbank" ${fin.pham_vi_tu_van === 'chi_vpbank' ? 'selected' : ''}>Chỉ VPBank</option></select></div>
        </div>
        <div class="grid3">
          <div><label>Doanh thu 12 tháng (VND) *</label><input type="number" name="doanh_thu_12_thang_vnd" min="0" value="${esc(fin.doanh_thu_12_thang_vnd ?? 20000000000)}" required></div>
          <div><label>Chi phí vận hành tháng (VND) *</label><input type="number" name="chi_phi_van_hanh_thang_vnd" min="0" value="${esc(fin.chi_phi_van_hanh_thang_vnd ?? 350000000)}" required></div>
          <div><label>Tiền khả dụng đầu kỳ (VND) *</label><input type="number" name="tien_kha_dung_vnd" value="${esc(fin.tien_kha_dung_vnd ?? 500000000)}" required></div>
        </div>
        <div class="grid3">
          <div><label>Biên lợi nhuận gộp (vd 0.22) *</label><input name="loi_nhuan_gop_pct" value="${esc(fin.loi_nhuan_gop_pct || '0.22')}" required></div>
          <div><label>OPEX / Doanh thu (vd 0.15) *</label><input name="chi_phi_van_hanh_tren_doanh_thu" value="${esc(fin.chi_phi_van_hanh_tren_doanh_thu || '0.15')}" required></div>
          <div><label>Số ngày tự xoay *</label><input type="number" name="so_ngay_co_the_tu_xoay" min="0" value="${esc(fin.so_ngay_co_the_tu_xoay ?? 0)}" required></div>
        </div>
        <div class="grid2">
          <div><label>Ngày chi bắt buộc</label><input type="date" name="ngay_chi_trong_yeu" value="${esc(fin.ngay_chi_trong_yeu || '')}"></div>
          <div><label>Ngày thu vụ dự kiến (nếu nông sản)</label><input type="date" name="ngay_thu_vu_du_kien" value="${esc(fin.ngay_thu_vu_du_kien || '')}"></div>
        </div>
        <button class="btn primary sectiongap" type="submit">Lưu Chỉ số tài chính</button>
      </form>`;
    } else if (state.profileTab === 'credit') {
      const tsOpts = ((state.meta && state.meta.loai_tsbd_options) || []).map((x) => `<option value="${esc(x.value)}" ${(cred.loai_tsbd || 'khong') === x.value ? 'selected' : ''}>${esc(x.label)}</option>`).join('');
      html = `<form id="modal-form-credit">
        <div class="grid3">
          <div><label>Ngân hàng chính *</label><input name="ngan_hang_chinh" value="${esc(cred.ngan_hang_chinh || 'VPBank')}" required></div>
          <div><label>Dư nợ hiện hữu (VND)</label><input type="number" name="du_no_hien_huu_vnd" min="0" value="${esc(cred.du_no_hien_huu_vnd ?? 0)}"></div>
          <div><label>Tổng hạn mức (VND)</label><input type="number" name="han_muc_tong_vnd" min="0" value="${esc(cred.han_muc_tong_vnd ?? 0)}"></div>
        </div>
        <div class="grid2">
          <div><label>Hạn mức chưa dùng (VND) *</label><input type="number" name="han_muc_chua_dung_vnd" min="0" value="${esc(cred.han_muc_chua_dung_vnd ?? 0)}" required></div>
          <div><label>Lãi suất hạn mức (vd 0.105) *</label><input name="lai_suat_han_muc_hien_huu" value="${esc(cred.lai_suat_han_muc_hien_huu ?? '0')}" required></div>
        </div>
        <div class="grid2">
          <div><label>Loại tài sản bảo đảm *</label><select name="loai_tsbd">${tsOpts}</select></div>
          <div><label>Giá trị TSBĐ (VND, =0 nếu không có) *</label><input type="number" name="gia_tri_tsbd_vnd" min="0" value="${esc(cred.gia_tri_tsbd_vnd ?? 0)}" required></div>
        </div>
        <div class="grid2">
          <div><label>Công nợ phải thu đã xác nhận (VND) *</label><input type="number" name="cong_no_xac_nhan_vnd" min="0" value="${esc(cred.cong_no_xac_nhan_vnd ?? 0)}" required></div>
          <div><label>Chi phí thực hiện đơn hàng (VND) *</label><input type="number" name="chi_phi_don_hang_vnd" min="0" value="${esc(cred.chi_phi_don_hang_vnd ?? 0)}" required></div>
        </div>
        <div class="grid2">
          <div><label>Doanh thu sàn TMĐT chờ về (VND) *</label><input type="number" name="doanh_thu_san_cho_ve_vnd" min="0" value="${esc(cred.doanh_thu_san_cho_ve_vnd ?? 0)}" required></div>
          <div><label>Giá trị chứng từ xuất khẩu (VND) *</label><input type="number" name="chung_tu_xuat_vnd" min="0" value="${esc(cred.chung_tu_xuat_vnd ?? 0)}" required></div>
        </div>
        <div class="grid2">
          <div><label>Chương trình chuỗi SCF *</label><select name="co_chuong_trinh_chuoi"><option value="0" ${!Number(cred.co_chuong_trinh_chuoi) ? 'selected' : ''}>Không (0)</option><option value="1" ${Number(cred.co_chuong_trinh_chuoi) === 1 ? 'selected' : ''}>Có (1)</option></select></div>
          <div><label>Có bộ chứng từ xuất khẩu *</label><select name="co_bo_chung_tu_xuat"><option value="0" ${!Number(cred.co_bo_chung_tu_xuat) ? 'selected' : ''}>Không (0)</option><option value="1" ${Number(cred.co_bo_chung_tu_xuat) === 1 ? 'selected' : ''}>Có (1)</option></select></div>
        </div>
        <button class="btn primary sectiongap" type="submit">Lưu Tín dụng &amp; TSBĐ</button>
      </form>`;
    } else if (state.profileTab === 'weekly') {
      const wRows = t.weekly_cashflow_forecasts || [];
      html = `<div class="rmbox" style="margin-top:0">
        <h3>Tạo nhanh khung dòng tiền 26 tuần</h3>
        <div class="grid3">
          <div><label>Thu trung bình/tuần (VND)</label><input type="number" id="gen-in" value="850000000"></div>
          <div><label>Chi trung bình/tuần (VND)</label><input type="number" id="gen-out" value="800000000"></div>
          <div><label>Tuần chi đột biến (vd 3,4)</label><input id="gen-spikes" value="3,4"></div>
        </div>
        <label>Chi cộng thêm ở tuần đột biến (VND)</label>
        <input type="number" id="gen-spike-add" value="1500000000">
        <div class="row" style="margin-top:12px">
          <button type="button" class="btn primary small" data-act="modal-gen-save-weekly">Tạo &amp; Lưu 26 tuần vào Database</button>
        </div>
      </div>
      ${wRows.length ? table(['Tuần', 'Từ ngày', 'Đến ngày', 'Thu kỳ vọng', 'Chi kỳ vọng', 'Số dư cuối'], wRows.map((r) => `<tr><td>${r.tuan}</td><td>${day(r.ngay_bat_dau)}</td><td>${day(r.ngay_ket_thuc)}</td><td>${num(r.thu_ky_vong_vnd)}</td><td>${num(r.chi_ky_vong_vnd)}</td><td>${num(r.so_du_cuoi_vnd)}</td></tr>`).join('')) : '<p class="muted" style="margin-top:12px">Chưa có dữ liệu 26 tuần.</p>'}`;
    } else if (state.profileTab === 'docs') {
      html = `<form id="modal-form-docs">
        ${docs.map((d, idx) => `<div class="kv">
          <span>${esc(d.ten_ho_so)} <small style="display:inline">(${esc(d.ma_ho_so)})</small></span>
          <select data-doc-idx="${idx}" style="width:180px;min-height:36px">
            <option value="co_san" ${d.trang_thai === 'co_san' ? 'selected' : ''}>Đã có sẵn</option>
            <option value="thieu" ${d.trang_thai === 'thieu' ? 'selected' : ''}>Đang thiếu</option>
          </select>
        </div>`).join('')}
        <button class="btn primary sectiongap" type="submit">Lưu trạng thái giấy tờ</button>
      </form>`;
    }

    el('profileEditBody').innerHTML = html;
  }

  // ==================== RENDER TỔNG THỂ ====================

  function render() {
    const isLogged = Boolean(state.token);
    const isSme = isLogged && state.role === 'sme' && state.step > 0;
    const isRm = isLogged && state.role === 'rm';

    el('close').hidden = !(isSme || isRm);
    el('close').textContent = isRm ? 'Đăng xuất RM' : 'Đóng hồ sơ';
    el('btn-edit-profile').hidden = !isSme;
    el('nav-workspace').hidden = isSme || isRm;
    el('nav-agents').hidden = isSme || isRm;
    el('conn-label').textContent = isRm
      ? `RM · ${(state.rmUser && state.rmUser.username) || ''}`
      : isSme
        ? `Hồ sơ · ${state.smeId}`
        : 'Hệ thống sẵn sàng';

    const root = el('root');
    if (isRm) {
      root.innerHTML = renderRmPortal();
      syncRmEditPreview(null);
      const chatLog = el('rm-chat-log');
      if (chatLog) chatLog.scrollTop = chatLog.scrollHeight;
      return;
    }

    if (!isSme || state.step === 0) {
      root.innerHTML = renderIntake();
      return;
    }

    if (state.step === 1) root.innerHTML = renderOverview();
    else if (state.step === 2) root.innerHTML = renderPriority();
    else root.innerHTML = renderSmeStep3();

    const chatbox = el('chatbox');
    if (chatbox) chatbox.scrollTop = chatbox.scrollHeight;
    const assistLog = el('sme-assist-log');
    if (assistLog) assistLog.scrollTop = assistLog.scrollHeight;
    if (state.step === 2 && state.role === 'sme' && !state.smeChat.loaded && !state.smeChat.loading) loadSmeAssistant();
  }

  // ==================== HÀNH ĐỘNG NGHIỆP VỤ ====================

  async function openSmeFlow(username, password, purpose, consentData, consentCic) {
    const loginRes = await apiFetch('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }, '');

    if (loginRes.role === 'rm') {
      setAuthSession(loginRes.session_token, 'rm');
      await loadRmPortalData();
      render();
      return;
    }

    setAuthSession(loginRes.session_token, 'sme');
    state.smeId = loginRes.sme_id;
    state.purpose = purpose || 'inventory';
    state.chat = [];
    state.needOk = false;
    state.aiAdvice = null;
    state.panel = 'summary';

    const cfRes = await apiFetch('/api/me/cashflow-preview', {
      method: 'POST',
      body: JSON.stringify({
        consent_data_sharing: Boolean(consentData),
        consent_cic: Boolean(consentCic),
        purpose: state.purpose,
      }),
    });

    await refreshSmeBundleFromServer(cfRes);
    state.step = 1;
    stopPolling();
    render();
    window.scrollTo(0, 0);
  }

  async function refreshSmeBundleFromServer(cfPreviewPayload = null) {
    const b = await apiFetch('/api/me/bundle');
    state.bundle = b;
    state.smeId = b.sme_id;
    state.purpose = b.purpose || state.purpose || 'inventory';
    state.position = (cfPreviewPayload && cfPreviewPayload.position) || b.position;
    state.forecast = (cfPreviewPayload && cfPreviewPayload.cashflow_forecast) || b.cashflow_preview;
    state.events = (cfPreviewPayload && cfPreviewPayload.events) || b.events || [];
    state.review = b.latest_review || { status: 'chua_gui' };
    if (cfPreviewPayload && cfPreviewPayload.risk_appetite) {
      state.riskAppetite = cfPreviewPayload.risk_appetite;
      state.choicePreview = cfPreviewPayload.choice_preview;
    }
  }

  async function enterStep2Priority() {
    const delta = (state.riskAppetite && state.riskAppetite.delta_risk) || 0;
    const raRes = await apiFetch('/api/me/risk-appetite', {
      method: 'POST',
      body: JSON.stringify({ delta_risk: delta }),
    });
    state.riskAppetite = raRes.risk_appetite;
    state.choicePreview = raRes.choice_preview;
    if (raRes.events) state.events = raRes.events;
    state.step = 2;
    render();
    window.scrollTo(0, 0);
  }

  async function sendPriorityChatMessage(rawMsg) {
    const msg = String(rawMsg || '').trim();
    if (!msg) return;
    const localReply = tryLocalChatAnswer(msg);
    if (localReply) {
      state.chat.push([msg, { message: localReply, local: true, confidence: 1 }]);
      render();
      el('message')?.focus({ preventScroll: true });
      return;
    }
    const curDelta = Number(el('slider')?.value ?? (state.riskAppetite ? state.riskAppetite.delta_risk : 0));
    const res = await apiFetch('/api/me/risk-appetite', {
      method: 'POST',
      body: JSON.stringify({ message: msg, current_delta_risk: curDelta }),
    });
    state.riskAppetite = res.risk_appetite;
    state.choicePreview = res.choice_preview;
    if (res.events) state.events = res.events;
    const masked = msg.replace(/\S+@\S+|(?:\d[ .-]*){5,}|\bSYN\w+/gi, '[đã ẩn]');
    state.chat.push([masked, res.advice]);
    render();
    el('message')?.focus({ preventScroll: true });
  }

  let sliderReqId = 0;
  async function handleSliderChange(deltaVal) {
    const myId = ++sliderReqId;
    try {
      const res = await apiFetch('/api/me/risk-appetite', {
        method: 'POST',
        body: JSON.stringify({ delta_risk: Number(deltaVal) }),
      });
      if (myId !== sliderReqId) return;
      state.riskAppetite = res.risk_appetite;
      state.choicePreview = res.choice_preview;
      render();
    } catch (err) {
      notice(err.message);
    }
  }

  async function confirmWeightsAndSubmit() {
    const delta = Number(el('slider')?.value ?? (state.riskAppetite ? state.riskAppetite.delta_risk : 0));
    const res = await apiFetch('/api/me/analyze', {
      method: 'POST',
      body: JSON.stringify({
        consent_data_sharing: true,
        consent_cic: true,
        delta_risk: delta,
        purpose: state.purpose,
        include_simulations: true,
        include_weekly_detail: true,
        save_run: true,
      }),
    });
    state.riskAppetite = res.risk_appetite;
    state.review = res.review;
    state.events = res.events || state.events;
    state.aiAdvice = null;
    state.panel = 'summary';
    await fetchSmeSnapshotQuiet();
    state.step = 3;
    render();
    startReviewPolling();
    window.scrollTo(0, 0);
  }

  async function loadRmPortalData(targetSmeId = '') {
    stopPolling();
    state.rmUser = await apiFetch('/api/rm/me');
    const sug = await apiFetch('/api/rm/chat/suggestions').catch(() => ({ items: [] }));
    state.rmSuggestions = sug.items || [];
    await refreshRmQueue(targetSmeId);
  }

  async function refreshRmQueue(preferredSme = '') {
    const q = state.rmFilter ? `?status=${encodeURIComponent(state.rmFilter)}` : '';
    const res = await apiFetch(`/api/rm/queue${q}`);
    state.rmQueue = res.items || [];
    const pickId = preferredSme
      || (state.rmQueue.some((x) => x.sme_id === state.rmSelectedSme) ? state.rmSelectedSme : (state.rmQueue[0] && state.rmQueue[0].sme_id))
      || '';
    if (pickId) {
      await openRmCaseDetail(pickId);
    } else {
      state.rmSelectedSme = '';
      state.rmCase = null;
    }
  }

  async function openRmCaseDetail(smeId) {
    state.rmSelectedSme = smeId;
    state.rmCase = await apiFetch(`/api/rm/cases/${encodeURIComponent(smeId)}`);
    state.rmEdit = initRmEditDefaults(state.rmCase.snapshot);
    state.rmAuditTest = null;
    state.rmChat = [];
    state.panel = 'summary';
  }

  async function sendRmChatQuestion(presetText = '') {
    if (!state.rmSelectedSme || state.rmChatSending) return;
    const input = el('rm-chat-input');
    const question = String(presetText || (input && input.value) || '').trim();
    if (!question) return;
    if (input) input.value = '';

    const historyPayload = state.rmChat.slice(-6).map((m) => ({
      role: m.role === 'user' ? 'user' : 'assistant',
      text: m.rawText,
    }));
    state.rmChat.push({ role: 'user', rawText: question, html: esc(question) });
    state.rmChatSending = true;
    render();

    try {
      const res = await apiFetch(`/api/rm/cases/${encodeURIComponent(state.rmSelectedSme)}/chat`, {
        method: 'POST',
        body: JSON.stringify({ message: question, history: historyPayload }),
      });
      const srcLabel = {
        soan_san: 'Đáp án soạn sẵn từ dữ liệu hệ thống',
        ai: 'AI diễn giải từ số liệu bản chụp',
        whatif_ai: 'Tính thử giả định (Engine tất định + AI)',
        whatif_engine: 'Tính thử giả định (Engine tất định)',
        he_thong: 'Thông báo hệ thống',
      }[res.nguon] || '';
      const verifyHtml = (res.can_xac_minh && res.can_xac_minh.length)
        ? `<div style="margin-top:6px"><b>RM cần kiểm tra:</b><ul>${res.can_xac_minh.map((v) => `<li>${esc(v)}</li>`).join('')}</ul></div>`
        : '';
      state.rmChat.push({
        role: 'assistant',
        rawText: res.tra_loi || '',
        html: `${formatRmChatMarkdown(res.tra_loi)}${verifyHtml}${srcLabel ? `<span class="src">${esc(srcLabel)}</span>` : ''}`,
        draftNote: res.ban_nhap_ghi_chu || '',
      });
    } catch (err) {
      state.rmChat.push({
        role: 'assistant',
        rawText: err.message,
        html: `<span class="negative">${esc(err.message)}</span>`,
      });
    } finally {
      state.rmChatSending = false;
      render();
    }
  }

  // ==================== SỰ KIỆN DOM ====================

  function readFormObj(formEl) {
    const fd = new FormData(formEl);
    const out = {};
    for (const [k, v] of fd.entries()) out[k] = v;
    return out;
  }

  function bindEvents() {
    const root = el('root');

    root.addEventListener('pointerover', (e) => {
      const dot = e.target.closest('[data-week]');
      if (dot && state.forecast && state.forecast.weekly_26 && el('weekinfo')) {
        el('weekinfo').innerHTML = weekInfoHtml(state.forecast.weekly_26, Number(dot.dataset.week));
      }
    });

    root.addEventListener('focusin', (e) => {
      const dot = e.target.closest('[data-week]');
      if (dot && state.forecast && state.forecast.weekly_26 && el('weekinfo')) {
        el('weekinfo').innerHTML = weekInfoHtml(state.forecast.weekly_26, Number(dot.dataset.week));
      }
    });

    root.addEventListener('input', (e) => {
      if (e.target.id && (e.target.id.startsWith('e-') || e.target.id === 'rm-note-sme')) {
        syncRmEditPreview(e.target);
      }
    });

    root.addEventListener('change', (e) => {
      if (e.target.id === 'slider') {
        handleSliderChange(Number(e.target.value));
      } else if (e.target.id === 'rm-status-filter') {
        state.rmFilter = e.target.value;
        runTask(async () => {
          await refreshRmQueue();
          render();
        });
      }
    });

    root.addEventListener('submit', (e) => {
      e.preventDefault();
      const id = e.target.id;

      if (id === 'rm-chat-form') {
        sendRmChatQuestion();
        return;
      }
      if (id === 'sme-assist-form') {
        sendSmeAssistant(el('sme-assist-input').value);
        return;
      }

      runTask(async () => {
        if (id === 'intake-sme-form') {
          await openSmeFlow(
            el('key').value.trim(),
            el('login-pw').value,
            el('purpose').value,
            el('dataOK').checked,
            el('cicOK').checked
          );
        } else if (id === 'intake-register-form') {
          const reg = await apiFetch('/api/auth/register', {
            method: 'POST',
            body: JSON.stringify({
              username: el('reg-user').value.trim(),
              password: el('reg-pw').value,
              ten_doanh_nghiep: el('reg-name').value.trim(),
              loai_hinh: el('reg-type').value,
              ma_nganh: el('reg-sector').value,
            }),
          }, '');
          setAuthSession(reg.session_token, 'sme');
          await refreshSmeBundleFromServer();
          state.step = 1;
          render();
          openProfileEditor();
          notice(`Đã tạo tài khoản ${reg.sme_id}. Vui lòng cập nhật dữ liệu hồ sơ để phân tích.`);
        } else if (id === 'intake-rm-form') {
          const lg = await apiFetch('/api/auth/login', {
            method: 'POST',
            body: JSON.stringify({ username: el('rm-user').value.trim(), password: el('rm-pw').value }),
          }, '');
          if (lg.role !== 'rm') throw new Error('Tài khoản này không phải tài khoản chuyên viên RM.');
          state.savedSmeToken = '';
          sessionStorage.removeItem('wc_saved_sme_token');
          setAuthSession(lg.session_token, 'rm');
          await loadRmPortalData();
          render();
        } else if (id === 'purpose-form') {
          const p = el('ov-purpose').value;
          const res = await apiFetch('/api/me/purpose', {
            method: 'PUT',
            body: JSON.stringify({ purpose: p }),
          });
          state.purpose = res.purpose;
          state.events = res.events || state.events;
          state.needOk = false;
          render();
          notice('Đã cập nhật mục đích sử dụng vốn.');
        } else if (id === 'ask-form') {
          await sendPriorityChatMessage(el('message').value);
        } else if (id === 'request-amount-form') {
          const res = await apiFetch('/api/me/review/request-amount', {
            method: 'POST',
            body: JSON.stringify({
              amount_vnd: Number(el('r-amount').value),
              note: el('r-note').value.trim(),
            }),
          });
          state.review = res.review;
          state.events = res.events || state.events;
          render();
          notice('Đã gửi đề nghị điều chỉnh số tiền cho chuyên viên RM.');
        } else if (id === 'quick-rm-unlock') {
          const code = el('quick-rm-pw').value.trim();
          const rmPw = code.toUpperCase() === 'DEMO2026' ? 'demo123' : code;
          const lg = await apiFetch('/api/auth/login', {
            method: 'POST',
            body: JSON.stringify({ username: 'rm01', password: rmPw }),
          }, '');
          state.savedSmeToken = state.token;
          sessionStorage.setItem('wc_saved_sme_token', state.token);
          setAuthSession(lg.session_token, 'rm');
          await loadRmPortalData(state.smeId);
          render();
          window.scrollTo(0, 0);
        } else if (id === 'rm-approve-form') {
          syncRmEditPreview(null);
          const rv = state.rmCase;
          const res = await apiFetch(`/api/rm/cases/${encodeURIComponent(rv.sme_id)}/decision`, {
            method: 'POST',
            body: JSON.stringify({
              review_id: rv.review_id,
              submitted_at: rv.submitted_at,
              decision: 'duyet',
              ghi_chu_gui_sme: el('rm-note-sme').value.trim(),
              ghi_chu_noi_bo: el('rm-note-internal').value.trim(),
              edit: state.rmEdit,
            }),
          });
          state.rmCase = res;
          await refreshRmQueue(rv.sme_id);
          render();
          notice(`Đã duyệt và gửi kết quả tư vấn cho ${rv.sme_id}.`);
        }
      });
    });

    root.addEventListener('click', (e) => {
      const b = e.target.closest('button');
      if (!b || b.disabled || (b.type === 'submit' && b.form)) return;
      const d = b.dataset;

      if (d.authtab) {
        state.authTab = d.authtab;
        render();
        return;
      }
      if (d.demo) {
        state.authTab = 'sme';
        state.selectedDemo = d.demo;
        state.purpose = d.purpose || 'inventory';
        render();
        return;
      }
      if (d.rmdemo) {
        if (el('rm-user')) el('rm-user').value = d.rmdemo;
        if (el('rm-pw')) el('rm-pw').value = 'demo123';
        return;
      }
      if (d.delta != null) {
        handleSliderChange(Number(d.delta));
        return;
      }
      if (d.msg) {
        runTask(() => sendPriorityChatMessage(d.msg));
        return;
      }
      if (d.panel) {
        if (state.role === 'rm') syncRmEditPreview(null);
        state.panel = d.panel;
        render();
        return;
      }
      if (d.rmsme) {
        runTask(async () => {
          await openRmCaseDetail(d.rmsme);
          render();
        });
        return;
      }
      if (d.reqdoc) {
        if (!state.rmEdit) state.rmEdit = initRmEditDefaults(state.rmCase.snapshot);
        if (!state.rmEdit.docs.includes(d.reqdoc)) state.rmEdit.docs.push(d.reqdoc);
        state.rmEdit.open = true;
        render();
        notice(`Đã thêm "${d.reqdoc}" vào mục chứng từ yêu cầu thêm.`);
        return;
      }
      if (d.rmtpl) {
        const noteBox = el('rm-note-sme');
        if (noteBox) {
          noteBox.value = NOTE_TEMPLATES[d.rmtpl] || '';
          syncRmEditPreview(noteBox);
        }
        return;
      }
      if (d.rmq) {
        sendRmChatQuestion(d.rmq);
        return;
      }
      if (d.smeq) {
        sendSmeAssistant(d.smeq);
        return;
      }
      if (d.insertNote != null) {
        const msgObj = state.rmChat[Number(d.insertNote)];
        if (msgObj && msgObj.draftNote && el('rm-note-sme')) {
          el('rm-note-sme').value = msgObj.draftNote;
          syncRmEditPreview(el('rm-note-sme'));
          notice('Đã chèn nội dung vào ô Lời nhắn gửi doanh nghiệp.');
        }
        return;
      }
      if (d.auditTest) {
        runTask(async () => {
          const res = await apiFetch(`/api/rm/cases/${encodeURIComponent(state.rmSelectedSme)}/audit-replay`, {
            method: 'POST',
            body: JSON.stringify({ error: d.auditTest }),
          });
          state.rmAuditTest = res.audit;
          render();
          el('rm-audit-test-box')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        });
        return;
      }

      runTask(async () => {
        switch (d.act) {
          case 'open-profile-modal':
            openProfileEditor();
            break;
          case 'go-weights':
            await enterStep2Priority();
            break;
          case 'back-cashflow':
            state.step = 1;
            render();
            window.scrollTo(0, 0);
            break;
          case 'copy-accountant': {
            const s = (state.forecast && state.forecast.summary) || {};
            const miss = ((state.bundle && state.bundle.tables && state.bundle.tables.credit_file_items) || [])
              .filter((x) => x.trang_thai === 'thieu').map((x) => x.ten_ho_so).join(', ') || 'không';
            const txt = [
              `Hồ sơ ${state.smeId}`,
              `Thiếu hụt thực tế: ${cash(s.tham_hut_thuc_te_vnd)} (đáy tuần ${s.tuan_so_du_thap_nhat})`,
              `Đệm an toàn BTC: ${cash(s.muc_an_toan_btc_vnd)}`,
              `Nhu cầu vốn có đệm: ${cash(s.nhu_cau_von_btc_vnd)}`,
              `Giấy tờ chung đang thiếu: ${miss}`,
            ].join('\n');
            try {
              await navigator.clipboard.writeText(txt);
              if (el('accBtn')) el('accBtn').textContent = 'Đã sao chép ✓';
            } catch {
              notice('Trình duyệt không cho phép sao chép tự động.');
            }
            break;
          }
          case 'confirm-weights':
            await confirmWeightsAndSubmit();
            break;
          case 'reopen-analysis':
            stopPolling();
            await apiFetch('/api/me/session-event', {
              method: 'POST',
              body: JSON.stringify({ event: 'Doanh nghiệp mở lại bước thiết lập trọng số', bump_version: true }),
            }).catch(() => {});
            await enterStep2Priority();
            break;
          case 'ask-ai-advisor': {
            notice('Đang gọi AI Advisor phân tích các gói vay…');
            state.aiAdvice = await apiFetch('/api/me/advise', { method: 'POST' });
            render();
            break;
          }
          case 'print':
            window.print();
            break;
          case 'download-json': {
            const blob = new Blob([JSON.stringify({ sme_id: state.smeId, review: state.review, snapshot: state.snapshot }, null, 2)], { type: 'application/json' });
            const link = document.createElement('a');
            link.href = URL.createObjectURL(blob);
            link.download = `Tu_van_${state.smeId}.json`;
            link.click();
            setTimeout(() => URL.revokeObjectURL(link.href), 1000);
            break;
          }
          case 'rm-refresh':
            await refreshRmQueue();
            render();
            break;
          case 'rm-back-to-sme': {
            const smeTok = state.savedSmeToken;
            state.savedSmeToken = '';
            sessionStorage.removeItem('wc_saved_sme_token');
            setAuthSession(smeTok, 'sme');
            await refreshSmeBundleFromServer();
            await fetchSmeSnapshotQuiet();
            state.step = 3;
            state.panel = 'summary';
            render();
            startReviewPolling();
            window.scrollTo(0, 0);
            break;
          }
          case 'rm-return': {
            const rv = state.rmCase;
            const code = el('rm-return-reason').value;
            const reasonMap = (state.meta && state.meta.return_reasons) || {};
            const note = (el('rm-note-sme') && el('rm-note-sme').value.trim()) || reasonMap[code] || '';
            state.rmCase = await apiFetch(`/api/rm/cases/${encodeURIComponent(rv.sme_id)}/decision`, {
              method: 'POST',
              body: JSON.stringify({
                review_id: rv.review_id,
                submitted_at: rv.submitted_at,
                decision: 'bo_sung',
                return_reason_code: code,
                ghi_chu_gui_sme: note,
                ghi_chu_noi_bo: el('rm-note-internal') ? el('rm-note-internal').value.trim() : '',
              }),
            });
            await refreshRmQueue(rv.sme_id);
            render();
            notice(`Đã trả lại hồ sơ ${rv.sme_id} để yêu cầu bổ sung.`);
            break;
          }
          case 'rm-reject': {
            const rv = state.rmCase;
            const code = el('rm-reject-reason').value;
            const note = (el('rm-reject-note') && el('rm-reject-note').value.trim()) || (el('rm-note-sme') && el('rm-note-sme').value.trim()) || '';
            if (note.length < 5) throw new Error('Vui lòng nhập ghi chú từ chối gửi doanh nghiệp (tối thiểu 5 ký tự).');
            state.rmCase = await apiFetch(`/api/rm/cases/${encodeURIComponent(rv.sme_id)}/decision`, {
              method: 'POST',
              body: JSON.stringify({
                review_id: rv.review_id,
                submitted_at: rv.submitted_at,
                decision: 'tu_choi',
                reject_reason_code: code,
                ghi_chu_gui_sme: note,
                ghi_chu_noi_bo: el('rm-note-internal') ? el('rm-note-internal').value.trim() : '',
              }),
            });
            await refreshRmQueue(rv.sme_id);
            render();
            notice(`Đã từ chối phương án của hồ sơ ${rv.sme_id}.`);
            break;
          }
        }
      });
    });

    // Modal cập nhật dữ liệu hồ sơ SME
    el('btn-edit-profile').addEventListener('click', openProfileEditor);
    el('closeProfileModal').addEventListener('click', () => el('profileModal').close());
    el('profileModal').addEventListener('click', (e) => {
      const btn = e.target.closest('button');
      if (!btn) return;
      if (btn.dataset.ptab) {
        state.profileTab = btn.dataset.ptab;
        renderProfileEditorModal();
      } else if (btn.dataset.act === 'modal-gen-save-weekly') {
        runTask(async () => {
          const fin = (state.bundle && state.bundle.tables && state.bundle.tables.financial_assessment) || {};
          const spikes = el('gen-spikes').value.split(',').map((s) => parseInt(s.trim(), 10)).filter((n) => n >= 1 && n <= 26);
          const gen = await apiFetch('/api/me/weekly-cashflow/generate', {
            method: 'POST',
            body: JSON.stringify({
              ngay_danh_gia: fin.ngay_danh_gia || '2026-12-03',
              tien_kha_dung_vnd: Number(fin.tien_kha_dung_vnd || 500000000),
              thu_hang_tuan_vnd: Number(el('gen-in').value || 0),
              chi_hang_tuan_vnd: Number(el('gen-out').value || 0),
              tuan_chi_dot_bien: spikes,
              chi_dot_bien_cong_them_vnd: Number(el('gen-spike-add').value || 0),
            }),
          });
          await apiFetch('/api/me/weekly-cashflow', {
            method: 'PUT',
            body: JSON.stringify({ rows: gen.rows }),
          });
          const cfRes = await apiFetch('/api/me/cashflow-preview', {
            method: 'POST',
            body: JSON.stringify({ consent_data_sharing: true, consent_cic: true, purpose: state.purpose }),
          });
          await refreshSmeBundleFromServer(cfRes);
          renderProfileEditorModal();
          render();
          notice('Đã tạo và lưu dòng tiền 26 tuần!');
        });
      }
    });

    el('profileModal').addEventListener('submit', (e) => {
      e.preventDefault();
      const fid = e.target.id;
      runTask(async () => {
        if (fid === 'modal-form-profile') {
          await apiFetch('/api/me/profile', { method: 'PUT', body: JSON.stringify(readFormObj(e.target)) });
        } else if (fid === 'modal-form-financial') {
          await apiFetch('/api/me/financial', { method: 'PUT', body: JSON.stringify(readFormObj(e.target)) });
        } else if (fid === 'modal-form-credit') {
          await apiFetch('/api/me/credit', { method: 'PUT', body: JSON.stringify(readFormObj(e.target)) });
        } else if (fid === 'modal-form-docs') {
          const docs = ((state.bundle && state.bundle.tables && state.bundle.tables.credit_file_items) || []).map((d, idx) => {
            const sel = e.target.querySelector(`[data-doc-idx="${idx}"]`);
            return { ...d, trang_thai: sel ? sel.value : d.trang_thai };
          });
          await apiFetch('/api/me/credit-files', { method: 'PUT', body: JSON.stringify({ rows: docs }) });
        }
        const cfRes = await apiFetch('/api/me/cashflow-preview', {
          method: 'POST',
          body: JSON.stringify({ consent_data_sharing: true, consent_cic: true, purpose: state.purpose }),
        }).catch(() => null);
        await refreshSmeBundleFromServer(cfRes);
        renderProfileEditorModal();
        render();
        notice('Đã lưu dữ liệu hồ sơ thành công!');
      });
    });

    // Dialogs hướng dẫn & đóng phiên
    el('help').onclick = () => el('helpbox').showModal();
    el('nav-help').onclick = () => el('helpbox').showModal();
    el('dismiss').onclick = () => el('helpbox').close();
    el('close').onclick = () => {
      if (state.role === 'rm') {
        runTask(async () => {
          await apiFetch('/api/auth/logout', { method: 'POST' }).catch(() => {});
          state.savedSmeToken = '';
          sessionStorage.removeItem('wc_saved_sme_token');
          setAuthSession('', '');
          state.step = 0;
          render();
        });
      } else {
        el('endbox').showModal();
      }
    };
    el('cancelClose').onclick = () => el('endbox').close();
    el('end').onclick = () => runTask(async () => {
      el('endbox').close();
      stopPolling();
      await apiFetch('/api/me/consent/revoke', { method: 'POST' }).catch(() => {});
      await apiFetch('/api/auth/logout', { method: 'POST' }).catch(() => {});
      state.savedSmeToken = '';
      sessionStorage.removeItem('wc_saved_sme_token');
      setAuthSession('', '');
      state.bundle = null;
      state.forecast = null;
      state.snapshot = null;
      state.review = null;
      state.step = 0;
      render();
    });
  }

  // ==================== KHỞI ĐỘNG ====================

  async function boot() {
    bindEvents();
    await runTask(async () => {
      state.meta = await apiFetch('/api/meta', {}, '');
      if (state.token) {
        try {
          if (state.role === 'rm') {
            await loadRmPortalData();
          } else {
            await refreshSmeBundleFromServer();
            if (state.review && state.review.status !== 'chua_gui') {
              await fetchSmeSnapshotQuiet();
              state.step = 3;
              startReviewPolling();
            } else if (state.forecast && state.forecast.summary) {
              state.step = 1;
            } else {
              state.step = 0;
            }
          }
        } catch {
          setAuthSession('', '');
          state.step = 0;
        }
      }
      render();
    });
  }

  document.addEventListener('DOMContentLoaded', boot);
})();
