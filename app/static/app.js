const state = {
  token: localStorage.getItem('wc_session_token') || '',
  role: localStorage.getItem('wc_role') || 'sme',
  review: null,
  reviewTimer: null,
  rm: { items: [], selected: null, detail: null, chat: [], suggestions: [], filter: '' },
  meta: null,
  bundle: null,
  weeklyRows: [],
  arRows: [],
  apRows: [],
  orderRows: [],
  docRows: [],
  deltaRisk: 0,
  riskAppetite: {
    delta_risk: 0,
    delta_risk_effective: 0,
    urgent: false,
    weights_pp: { dap_ung: 34, chi_phi: 36, kip_tien_do: 16, ky_han: 14 },
    floor_hit: false,
  },
};

const fmtVnd = (n) => {
  if (n === null || n === undefined || n === '') return '—';
  return Number(n).toLocaleString('vi-VN') + ' đ';
};

// ---------- Diễn đạt mã kỹ thuật bằng ngôn ngữ tự nhiên ----------
const BLOCKER_TEXT = {
  BASELINE_REJECTED: 'Chưa đạt ngưỡng đánh giá cơ bản (số tiền quá nhỏ, thời gian dùng vốn quá dài hoặc chưa xác định ngày trả nợ)',
  LATE_DISBURSEMENT_OR_BRIDGE_UNVERIFIED: 'Tiền giải ngân về chậm hơn ngày cần chi và chưa có cách bù đắp khoảng chậm đó',
  TENOR_EXCEEDED: 'Thời gian dùng vốn vượt 1,5 lần kỳ hạn tối đa của gói vay',
  FUNDING_GAP_UNVERIFIED: 'Gói vay không đủ bù toàn bộ nhu cầu vốn, phần còn thiếu chưa có nguồn',
  STRUCTURAL_DEFICIT: 'Doanh nghiệp đang thiếu hụt cơ cấu (lợi nhuận gộp không đủ bù chi phí vận hành)',
  NAMED_SOURCE_MISSING: 'Chưa có khoản thu cụ thể nào để dùng trả nợ',
  NAMED_SOURCE_INSUFFICIENT: 'Các khoản thu dự kiến không đủ để trả gốc, lãi và phí',
  POST_FINANCING_NEGATIVE: 'Sau khi vay, dòng tiền vẫn bị âm ở một số tuần',
  POST_FINANCING_BELOW_BUFFER: 'Sau khi vay, tiền mặt có tuần xuống dưới mức an toàn',
  SCHEDULE_OUTSIDE_HORIZON: 'Lịch giải ngân hoặc trả nợ nằm ngoài 26 tuần dự báo',
  REPAYMENT_DATE_MISSING: 'Chưa có ngày trả nợ',
};

const DECISION_TEXT = {
  chua_du_thong_tin_ho_so_can_cap_nhat: 'Hồ sơ chưa đủ thông tin, cần bổ sung',
  ho_so_thieu_du_bao_dong_tien_26_tuan: 'Thiếu dự báo dòng tiền 26 tuần',
  khong_can_von: 'Chưa cần vay vốn',
  khong_nen_vay_thieu_hut_co_cau: 'Không nên vay: hoạt động kinh doanh đang thiếu hụt cơ cấu',
  phuong_an_co_dieu_kien_rm_xac_minh: 'Có phương án phù hợp, chờ chuyên viên xác minh',
  chua_co_phuong_an_an_toan_du_bang_chung: 'Chưa có phương án an toàn đủ bằng chứng',
};

const STATUS_TEXT = {
  DRAFT_RM_REVIEW_REQUIRED: 'Dự thảo, chờ chuyên viên xem xét',
  DRAFT_INCOMPLETE_PROFILE: 'Dự thảo, hồ sơ chưa đủ thông tin',
  DRAFT_INCOMPLETE_CASHFLOW: 'Dự thảo, thiếu dòng tiền 26 tuần',
  BLOCKED_OR_UNVERIFIED: 'Chưa đạt yêu cầu an toàn',
  CONDITIONAL_RM_REVIEW: 'Đạt, chờ chuyên viên xác minh',
  CONDITIONAL_STRESS_MITIGATION_AND_RM_REVIEW: 'Đạt, cần biện pháp giảm rủi ro và chờ chuyên viên xác minh',
  CONDITIONAL_DOCUMENTS_REQUIRED: 'Cần bổ sung chứng từ',
};

const RULE_TEXT = {
  R01: 'Phạm vi hoặc đối tượng không phù hợp',
  R02: 'Lịch sử tín dụng (nhóm nợ CIC, nợ quá hạn)',
  R03: 'Thời gian hoạt động chưa đủ',
  R04: 'Doanh thu chưa đạt mức tối thiểu',
  R05: 'Ngành nghề không thuộc diện tài trợ',
  R06: 'Chưa đáp ứng điều kiện riêng của sản phẩm',
  R07: 'Chưa có chương trình tài trợ chuỗi cung ứng',
  R08: 'Thiếu tài sản bảo đảm theo yêu cầu',
  R09: 'Thiếu nguồn tài trợ đối ứng (hóa đơn, đơn hàng, chứng từ...)',
  R10: 'Chưa đạt điều kiện vay tuần hoàn VPBank',
};

const SCOPE_TEXT = { thi_truong: 'toàn thị trường', chi_vpbank: 'chỉ sản phẩm VPBank' };

// Chuyển mã còn sót trong văn bản (kể cả lời AI) sang câu tiếng Việt.
const _CODE_TEXT = {
  ...BLOCKER_TEXT,
  ...STATUS_TEXT,
  ...DECISION_TEXT,
  ...Object.fromEntries(Object.entries(RULE_TEXT).map(([k, v]) => [k, `điều kiện «${v}»`])),
  'loan_approved = 0': 'chưa được phê duyệt vay',
};
const _CODE_RE = new RegExp(
  Object.keys(_CODE_TEXT).sort((a, b) => b.length - a.length)
    .map((k) => k.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|'),
  'g',
);
const humanize = (s) => String(s ?? '').replace(_CODE_RE, (m) => _CODE_TEXT[m]);

const decisionText = (c) => DECISION_TEXT[c] || humanize(c);
const statusText = (c) => STATUS_TEXT[c] || humanize(c);
const ruleText = (c) => RULE_TEXT[c] || c;

function blockersHtml(raw) {
  const items = String(raw || '').split('|').filter(Boolean);
  if (!items.length) return '<span class="tag tag-pass">Không có vấn đề</span>';
  return `<ul style="margin:0;padding-left:18px;">${items.map((b) =>
    `<li title="${esc(b)}">${esc(BLOCKER_TEXT[b] || b)}</li>`).join('')}</ul>`;
}

// "DH-SME0001-01@2027-03-08:6635058000|..." -> "Đơn hàng/hóa đơn DH-SME0001-01: dự kiến thu 08/03/2027, 6.635.058.000 đ"
function sourcesText(raw) {
  const items = String(raw || '').split('|').filter(Boolean);
  if (!items.length) return '—';
  return items.map((it) => {
    const m = it.match(/^(.+?)@(\d{4})-(\d{2})-(\d{2}):(-?\d+)$/);
    return m ? `${esc(m[1])}: dự kiến thu ${m[4]}/${m[3]}/${m[2]}, ${fmtVnd(m[5])}` : esc(it);
  }).join('<br>');
}

function showToast(msg, isError = false) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.style.background = isError ? '#991b1b' : '#1e293b';
  el.classList.remove('hidden');
  setTimeout(() => el.classList.add('hidden'), 3400);
}

async function apiFetch(path, options = {}) {
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
  if (state.token) headers['Authorization'] = `Bearer ${state.token}`;
  const res = await fetch(path, { ...options, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && state.token) {
      setSession('');
    }
    throw new Error(data.detail || 'Có lỗi xảy ra khi gọi máy chủ.');
  }
  return data;
}

function setSession(token, role) {
  stopReviewPolling();
  state.token = token || '';
  if (role) state.role = role;
  if (state.token) {
    localStorage.setItem('wc_session_token', state.token);
    localStorage.setItem('wc_role', state.role);
  } else {
    localStorage.removeItem('wc_session_token');
    localStorage.removeItem('wc_role');
    state.review = null;
  }
  const isRm = state.role === 'rm';
  document.getElementById('auth-view').classList.toggle('hidden', Boolean(state.token));
  document.getElementById('portal-view').classList.toggle('hidden', !state.token || isRm);
  document.getElementById('rm-view').classList.toggle('hidden', !state.token || !isRm);
}

function populateSelect(el, items, valueKey = null, labelKey = null, keepFirst = true) {
  const first = keepFirst && el.options.length ? el.options[0].outerHTML : '';
  el.innerHTML = first + items.map((it) => {
    const val = valueKey ? it[valueKey] : it;
    const lbl = labelKey ? `${it[labelKey]} (${it[valueKey]})` : it;
    return `<option value="${val}">${lbl}</option>`;
  }).join('');
}

async function initMeta() {
  state.meta = await apiFetch('/api/meta');
  populateSelect(document.getElementById('reg-loai-hinh'), state.meta.loai_hinh_options);
  populateSelect(document.getElementById('sel-loai-hinh'), state.meta.loai_hinh_options);
  populateSelect(document.getElementById('reg-ma-nganh'), state.meta.sectors, 'value', 'label');
  populateSelect(document.getElementById('sel-ma-nganh'), state.meta.sectors, 'value', 'label');
  populateSelect(document.getElementById('sel-pham-vi'), state.meta.pham_vi_options, 'value', 'label');
  populateSelect(document.getElementById('sel-loai-tsbd'), state.meta.loai_tsbd_options, 'value', 'label');

  const demoWrap = document.getElementById('demo-buttons');
  demoWrap.innerHTML = state.meta.demo_accounts.map((d) =>
    `<button type="button" class="demo-chip" data-user="${d.username}" data-pw="${d.password}">${d.sme_id}</button>`
  ).join('');
  const rmWrap = document.getElementById('rm-demo-buttons');
  rmWrap.innerHTML = (state.meta.rm_demo_accounts || []).map((d) =>
    `<button type="button" class="demo-chip" data-user="${esc(d.username)}" data-pw="${esc(d.password)}" title="${esc(d.ho_ten)}">${esc(d.username)}</button>`
  ).join('');
  [demoWrap, rmWrap].forEach((wrap) => wrap.querySelectorAll('.demo-chip').forEach((btn) => {
    btn.addEventListener('click', async () => {
      document.getElementById('login-username').value = btn.dataset.user;
      document.getElementById('login-password').value = btn.dataset.pw;
      await doLogin(btn.dataset.user, btn.dataset.pw);
    });
  }));
}

async function doLogin(username, password) {
  try {
    const res = await apiFetch('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    });
    setSession(res.session_token, res.role || 'sme');
    if (res.role === 'rm') {
      await loadRmPortal();
      showToast(`Đã đăng nhập RM: ${res.ho_ten}`);
    } else {
      await loadBundle();
      showToast(`Đã đăng nhập: ${res.ten_doanh_nghiep} (${res.sme_id})`);
    }
  } catch (err) {
    showToast(err.message, true);
  }
}

function switchTab(tabId) {
  document.querySelectorAll('.nav-item').forEach((b) => b.classList.toggle('active', b.dataset.tab === tabId));
  document.querySelectorAll('.tab-panel').forEach((p) => p.classList.toggle('hidden', p.id !== tabId));
}

function fillForm(formId, obj) {
  const form = document.getElementById(formId);
  Array.from(form.elements).forEach((el) => {
    if (!el.name) return;
    const v = obj && obj[el.name] !== undefined && obj[el.name] !== null ? obj[el.name] : '';
    el.value = String(v);
  });
}

function readForm(formId) {
  const form = document.getElementById(formId);
  const out = {};
  Array.from(form.elements).forEach((el) => {
    if (!el.name) return;
    out[el.name] = el.value;
  });
  return out;
}

function updateHeaderAndDots(bundle, audit) {
  const prof = bundle.tables.sme_profile;
  document.getElementById('hdr-sme-id').textContent = bundle.sme_id;
  document.getElementById('hdr-agent-code').textContent = bundle.sme_id;
  document.getElementById('hdr-sme-name').textContent = prof.ten_doanh_nghiep || bundle.sme_id;
  document.getElementById('hdr-comp-pct').textContent = `${audit.completeness_pct}%`;
  document.getElementById('hdr-comp-bar').style.width = `${audit.completeness_pct}%`;

  const st = audit.section_status;
  document.getElementById('dot-profile').className = `dot ${st.sme_profiles.ready ? 'ok' : 'warn'}`;
  document.getElementById('dot-financial').className = `dot ${st.sme_financial_assessments.ready ? 'ok' : 'warn'}`;
  document.getElementById('dot-credit').className = `dot ${st.sme_credit_collateral.ready ? 'ok' : 'warn'}`;
  document.getElementById('dot-weekly').className = `dot ${st.weekly_cashflow_forecasts.ready ? 'ok' : 'warn'}`;
  document.getElementById('dot-ar').className = `dot ${(st.accounts_receivable.open_invoices > 0 || st.sales_orders.active_orders > 0) ? 'ok' : ''}`;
  document.getElementById('dot-docs').className = `dot ${st.credit_file_items.missing_count === 0 ? 'ok' : 'warn'}`;
}

function renderWeeklyTable() {
  const tbody = document.getElementById('weekly-tbody');
  if (!state.weeklyRows.length) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:#64748b;padding:20px;">Chưa có dữ liệu dòng tiền 26 tuần. Bấm <strong>"Tạo bảng 26 tuần"</strong> ở trên để khởi tạo nhanh.</td></tr>`;
    return;
  }
  let bal = Number(document.querySelector('#form-financial [name="tien_kha_dung_vnd"]').value || state.weeklyRows[0].so_du_dau_vnd || 0);
  tbody.innerHTML = state.weeklyRows.map((r, idx) => {
    const inflow = Number(r.thu_ky_vong_vnd || 0);
    const outflow = Number(r.chi_ky_vong_vnd || 0);
    const openBal = bal;
    const endBal = openBal + inflow - outflow;
    bal = endBal;
    return `
      <tr>
        <td><strong>Tuần ${r.tuan}</strong></td>
        <td>${r.ngay_bat_dau || '—'}</td>
        <td>${r.ngay_ket_thuc || '—'}</td>
        <td>${fmtVnd(openBal)}</td>
        <td><input type="number" min="0" step="1000000" data-wk-idx="${idx}" data-wk-field="thu_ky_vong_vnd" value="${inflow}" /></td>
        <td><input type="number" min="0" step="1000000" data-wk-idx="${idx}" data-wk-field="chi_ky_vong_vnd" value="${outflow}" /></td>
        <td class="${endBal < 0 ? 'num-neg' : 'num-pos'}">${fmtVnd(endBal)}</td>
      </tr>
    `;
  }).join('');

  tbody.querySelectorAll('input').forEach((inp) => {
    inp.addEventListener('change', () => {
      const i = Number(inp.dataset.wkIdx);
      state.weeklyRows[i][inp.dataset.wkField] = Number(inp.value || 0);
      renderWeeklyTable();
    });
  });
}

function renderArTable() {
  const tbody = document.getElementById('ar-tbody');
  if (!state.arRows.length) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;color:#64748b;padding:14px;">Chưa có hóa đơn phải thu nào.</td></tr>`;
    return;
  }
  tbody.innerHTML = state.arRows.map((r, idx) => `
    <tr>
      <td><input type="text" data-ar-idx="${idx}" data-f="invoice_id" value="${r.invoice_id || ''}" /></td>
      <td><input type="text" data-ar-idx="${idx}" data-f="ten_khach_hang" value="${r.ten_khach_hang || ''}" /></td>
      <td>
        <select data-ar-idx="${idx}" data-f="phan_loai_khach">
          <option value="doanh_nghiep" ${r.phan_loai_khach !== 'san_tmdt' ? 'selected' : ''}>Doanh nghiệp / Đại lý</option>
          <option value="san_tmdt" ${r.phan_loai_khach === 'san_tmdt' ? 'selected' : ''}>Sàn TMĐT</option>
        </select>
      </td>
      <td><input type="date" data-ar-idx="${idx}" data-f="ngay_thu_du_kien" value="${r.ngay_thu_du_kien || ''}" /></td>
      <td><input type="number" min="0" data-ar-idx="${idx}" data-f="con_lai_vnd" value="${r.con_lai_vnd || 0}" /></td>
      <td>
        <select data-ar-idx="${idx}" data-f="xac_nhan_cong_no">
          <option value="1" ${Number(r.xac_nhan_cong_no) === 1 ? 'selected' : ''}>Đã XN (1)</option>
          <option value="0" ${Number(r.xac_nhan_cong_no) !== 1 ? 'selected' : ''}>Chưa (0)</option>
        </select>
      </td>
      <td>
        <select data-ar-idx="${idx}" data-f="bo_chung_tu_xuat">
          <option value="0" ${Number(r.bo_chung_tu_xuat) !== 1 ? 'selected' : ''}>Không (0)</option>
          <option value="1" ${Number(r.bo_chung_tu_xuat) === 1 ? 'selected' : ''}>Có (1)</option>
        </select>
      </td>
      <td><button type="button" class="btn-danger-sm" data-del-ar="${idx}">Xóa</button></td>
    </tr>
  `).join('');

  tbody.querySelectorAll('input, select').forEach((el) => {
    el.addEventListener('change', () => {
      state.arRows[Number(el.dataset.arIdx)][el.dataset.f] = el.value;
    });
  });
  tbody.querySelectorAll('[data-del-ar]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.arRows.splice(Number(btn.dataset.delAr), 1);
      renderArTable();
    });
  });
}

function renderApTable() {
  const tbody = document.getElementById('ap-tbody');
  if (!tbody) return;
  if (!state.apRows.length) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;color:#64748b;padding:14px;">Chưa có hóa đơn phải trả nhà cung cấp nào.</td></tr>`;
    return;
  }
  tbody.innerHTML = state.apRows.map((r, idx) => `
    <tr>
      <td><input type="text" data-ap-idx="${idx}" data-f="bill_id" value="${esc(r.bill_id || '')}" /></td>
      <td><input type="text" data-ap-idx="${idx}" data-f="ten_nha_cung_cap" value="${esc(r.ten_nha_cung_cap || '')}" /></td>
      <td><input type="date" data-ap-idx="${idx}" data-f="han_thanh_toan" value="${esc(r.han_thanh_toan || '')}" /></td>
      <td><input type="number" min="0" data-ap-idx="${idx}" data-f="gia_tri_vnd" value="${Number(r.gia_tri_vnd || 0)}" /></td>
      <td><input type="number" min="0" data-ap-idx="${idx}" data-f="da_tra_vnd" value="${Number(r.da_tra_vnd || 0)}" /></td>
      <td><input type="number" min="0" data-ap-idx="${idx}" data-f="con_lai_vnd" value="${Number(r.con_lai_vnd || 0)}" /></td>
      <td>
        <select data-ap-idx="${idx}" data-f="trang_thai">
          <option value="chua_den_han" ${r.trang_thai !== 'qua_han' && r.trang_thai !== 'da_tra' ? 'selected' : ''}>Chưa đến hạn</option>
          <option value="qua_han" ${r.trang_thai === 'qua_han' ? 'selected' : ''}>Quá hạn</option>
          <option value="da_tra" ${r.trang_thai === 'da_tra' ? 'selected' : ''}>Đã trả</option>
        </select>
      </td>
      <td><button type="button" class="btn-danger-sm" data-del-ap="${idx}">Xóa</button></td>
    </tr>
  `).join('');

  tbody.querySelectorAll('input, select').forEach((el) => {
    el.addEventListener('change', () => {
      state.apRows[Number(el.dataset.apIdx)][el.dataset.f] = el.value;
    });
  });
  tbody.querySelectorAll('[data-del-ap]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.apRows.splice(Number(btn.dataset.delAp), 1);
      renderApTable();
    });
  });
}

function fmtDelta(n) {
  const v = Number(n || 0);
  return v > 0 ? `+${v}` : String(v);
}

function renderRiskAppetiteWidget(ra, advice = null) {
  if (ra) {
    state.riskAppetite = ra;
    state.deltaRisk = Number(ra.delta_risk || 0);
  }
  const cur = state.riskAppetite;
  const slider = document.getElementById('ra-slider');
  if (slider) slider.value = String(cur.delta_risk || 0);

  const badge = document.getElementById('ra-mode-badge');
  if (badge) {
    badge.className = `tag ${cur.urgent ? 'tag-warn' : 'tag-pass'}`;
    badge.textContent = cur.urgent ? 'Chế độ khẩn cấp (sàn tiến độ 28%)' : 'Chế độ bình thường (sàn 8%)';
  }
  const disp = document.getElementById('ra-delta-display');
  if (disp) {
    const floorNote = cur.floor_hit ? ' · chạm sàn an toàn' : '';
    disp.textContent = `Δ = ${fmtDelta(cur.delta_risk)} (hiệu lực ${fmtDelta(cur.delta_risk_effective)}${floorNote})`;
  }
  const bars = document.getElementById('ra-weights-bars');
  if (bars && cur.weights_pp) {
    const items = [
      ['Mức phủ nhu cầu', cur.weights_pp.dap_ung],
      ['Điểm chi phí', cur.weights_pp.chi_phi],
      ['Kịp tiến độ', cur.weights_pp.kip_tien_do],
      ['Kỳ hạn phù hợp', cur.weights_pp.ky_han],
    ];
    bars.innerHTML = items.map(([lbl, pct]) => `
      <div class="ra-w-box">
        <div class="ra-w-top"><span>${esc(lbl)}</span><strong>${esc(pct)}%</strong></div>
        <div class="ra-w-track"><div class="ra-w-fill" style="width:${Math.min(100, Number(pct) * 1.8)}%"></div></div>
      </div>
    `).join('');
  }
  const advBox = document.getElementById('ra-advice-box');
  if (advBox) {
    if (advice) {
      advBox.className = `ra-advice ${advice.clarify ? 'clarify' : ''}`;
      const meta = advice.delta === null
        ? 'Tra cứu dữ liệu phiên (giữ nguyên trọng số)'
        : `Đề xuất Δ = ${fmtDelta(advice.delta)} · Độ tự tin ${(Number(advice.confidence || 0) * 100).toFixed(0)}%`;
      advBox.innerHTML = `<strong>${esc(advice.message)}</strong><div class="subtext" style="margin-top:3px;">${esc(meta)}</div>`;
      advBox.classList.remove('hidden');
    } else if ( advice === false ) {
      advBox.classList.add('hidden');
    }
  }
}

async function updateRiskAppetite(payload) {
  try {
    const body = payload.message !== undefined
      ? { message: payload.message, current_delta_risk: state.deltaRisk }
      : { delta_risk: Number(payload.delta_risk || 0), current_delta_risk: state.deltaRisk };
    const res = await apiFetch('/api/me/risk-appetite', {
      method: 'POST',
      body: JSON.stringify(body),
    });
    renderRiskAppetiteWidget(res.risk_appetite, res.advice);
  } catch (err) {
    showToast(err.message, true);
  }
}

function riskAppetiteSummaryLine(ra) {
  if (!ra || !ra.weights_pp) return '';
  const w = ra.weights_pp;
  const mode = ra.urgent ? 'Khẩn cấp' : 'Bình thường';
  return `Khẩu vị rủi ro: Δ = ${fmtDelta(ra.delta_risk)} (hiệu lực ${fmtDelta(ra.delta_risk_effective)}, ${mode}) — Trọng số: Mức phủ ${w.dap_ung}% · Chi phí ${w.chi_phi}% · Kịp tiến độ ${w.kip_tien_do}% · Kỳ hạn ${w.ky_han}%.`;
}

function renderOrdersTable() {
  const tbody = document.getElementById('orders-tbody');
  if (!state.orderRows.length) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;color:#64748b;padding:14px;">Chưa có hợp đồng / đơn hàng chưa giao nào.</td></tr>`;
    return;
  }
  tbody.innerHTML = state.orderRows.map((r, idx) => `
    <tr>
      <td><input type="text" data-od-idx="${idx}" data-f="order_id" value="${r.order_id || ''}" /></td>
      <td><input type="text" data-od-idx="${idx}" data-f="ten_khach_hang" value="${r.ten_khach_hang || ''}" /></td>
      <td><input type="date" data-od-idx="${idx}" data-f="ngay_thu_tien_du_kien" value="${r.ngay_thu_tien_du_kien || ''}" /></td>
      <td><input type="number" min="0" data-od-idx="${idx}" data-f="gia_tri_hop_dong_vnd" value="${r.gia_tri_hop_dong_vnd || 0}" /></td>
      <td><input type="number" min="0" data-od-idx="${idx}" data-f="chi_phi_thuc_hien_vnd" value="${r.chi_phi_thuc_hien_vnd || 0}" /></td>
      <td><input type="number" min="0" data-od-idx="${idx}" data-f="da_tam_ung_vnd" value="${r.da_tam_ung_vnd || 0}" /></td>
      <td>
        <select data-od-idx="${idx}" data-f="la_nguon_tai_tro_don_hang">
          <option value="1" ${Number(r.la_nguon_tai_tro_don_hang) === 1 ? 'selected' : ''}>Có (1)</option>
          <option value="0" ${Number(r.la_nguon_tai_tro_don_hang) !== 1 ? 'selected' : ''}>Không (0)</option>
        </select>
      </td>
      <td><button type="button" class="btn-danger-sm" data-del-od="${idx}">Xóa</button></td>
    </tr>
  `).join('');

  tbody.querySelectorAll('input, select').forEach((el) => {
    el.addEventListener('change', () => {
      state.orderRows[Number(el.dataset.odIdx)][el.dataset.f] = el.value;
    });
  });
  tbody.querySelectorAll('[data-del-od]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.orderRows.splice(Number(btn.dataset.delOd), 1);
      renderOrdersTable();
    });
  });
}

function renderDocsList() {
  const wrap = document.getElementById('docs-list');
  wrap.innerHTML = state.docRows.map((d, idx) => `
    <div class="doc-row">
      <div>
        <strong>${d.ten_ho_so}</strong>
        <div class="subtext">Mã hồ sơ: <code>${d.ma_ho_so}</code></div>
      </div>
      <select data-doc-idx="${idx}" style="padding:7px 12px;border-radius:8px;border:1px solid #cbd3e3;">
        <option value="co_san" ${d.trang_thai === 'co_san' ? 'selected' : ''}>Đã có sẵn</option>
        <option value="thieu" ${d.trang_thai !== 'co_san' ? 'selected' : ''}>Đang còn thiếu</option>
      </select>
    </div>
  `).join('');
  wrap.querySelectorAll('select').forEach((sel) => {
    sel.addEventListener('change', () => {
      state.docRows[Number(sel.dataset.docIdx)].trang_thai = sel.value;
    });
  });
}

async function loadBundle() {
  const me = await apiFetch('/api/auth/me');
  document.getElementById('hdr-username').textContent = me.username;
  const data = await apiFetch('/api/me/bundle');
  state.bundle = data;

  fillForm('form-profile', data.tables.sme_profile);
  fillForm('form-financial', data.tables.financial_assessment);
  fillForm('form-credit', data.tables.credit_collateral);

  state.weeklyRows = data.tables.weekly_cashflow_forecasts || [];
  state.arRows = (data.tables.accounts_receivable || []).slice(0, 50);
  state.apRows = (data.tables.accounts_payable || []).slice(0, 50);
  state.orderRows = data.tables.sales_orders || [];
  state.docRows = data.tables.credit_file_items || [];

  renderWeeklyTable();
  renderArTable();
  renderApTable();
  renderOrdersTable();
  renderDocsList();
  updateHeaderAndDots(data, data.profile_audit);
  await updateRiskAppetite({ delta_risk: state.deltaRisk });
  await refreshReview(true);
}

function renderAnalysisResult(res) {
  const out = document.getElementById('analysis-output');
  const audit = res.profile_audit;
  const sum = res.cashflow_forecast && res.cashflow_forecast.summary;

  let auditHtml = '';
  if (audit.missing_critical_items.length > 0) {
    auditHtml += `
      <div class="alert-card alert-err">
        <strong>Cảnh báo: Hồ sơ chưa đủ thông tin bắt buộc (${audit.completeness_pct}% hoàn thiện - Chế độ: ${res.analysis_mode})</strong>
        <p style="margin:6px 0;">Doanh nghiệp đang thiếu các thông tin cốt lõi sau nên hệ thống chưa thể chạy trọn vẹn mô hình tài trợ:</p>
        <ul style="margin:6px 0 0;padding-left:20px;">
          ${audit.missing_critical_items.map((m) => `<li><strong>[${m.section}] ${m.label}:</strong> ${m.impact}</li>`).join('')}
        </ul>
      </div>
    `;
  }
  if (audit.weakness_and_warning_items.length > 0) {
    auditHtml += `
      <div class="alert-card alert-warn">
        <strong>Đánh giá chất lượng hồ sơ: Còn ${audit.weakness_and_warning_items.length} điểm thiếu sót / cần củng cố</strong>
        <ul style="margin:6px 0 0;padding-left:20px;">
          ${audit.weakness_and_warning_items.map((w) => `<li>${w.message}</li>`).join('')}
        </ul>
      </div>
    `;
  }
  if (!audit.missing_critical_items.length && !audit.weakness_and_warning_items.length) {
    auditHtml += `<div class="alert-card alert-ok"><strong>Hồ sơ đầy đủ (${audit.completeness_pct}%):</strong> Đã có đủ dữ liệu tài chính, dòng tiền 26 tuần, chứng từ đối ứng và giấy tờ cơ bản.</div>`;
  }

  let kpiHtml = '';
  if (sum) {
    kpiHtml = `
      <div class="kpi-grid">
        <div class="kpi-box">
          <div class="kpi-label">Nhu cầu vốn lưu động (BTC)</div>
          <div class="kpi-val">${fmtVnd(sum.nhu_cau_von_btc_vnd)}</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">Đáy dòng tiền 26 tuần</div>
          <div class="kpi-val ${sum.so_du_thap_nhat_vnd < 0 ? 'num-neg' : 'num-pos'}">${fmtVnd(sum.so_du_thap_nhat_vnd)} (Tuần ${sum.tuan_so_du_thap_nhat})</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">Mức đệm an toàn BTC</div>
          <div class="kpi-val">${fmtVnd(sum.muc_an_toan_btc_vnd)}</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">Thiếu hụt cơ cấu</div>
          <div class="kpi-val">${sum.thieu_hut_co_cau ? '<span class="tag tag-fail">CÓ (Lỗ vận hành)</span>' : '<span class="tag tag-pass">Không</span>'}</div>
        </div>
      </div>
    `;
  }

  out.innerHTML = auditHtml + kpiHtml;
}

// ---------- Xếp hạng gói vay & tư vấn AI ----------
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => (
  { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
));

const VERDICT_UI = {
  co_phuong_an_an_toan: ['Có phương án an toàn', 'tag-pass'],
  chua_co_phuong_an_an_toan: ['Chưa có phương án an toàn', 'tag-warn'],
  khong_can_von: ['Không cần vay vốn', 'tag-pass'],
  khong_nen_vay_thieu_hut_co_cau: ['Không nên vay: thiếu hụt cơ cấu', 'tag-fail'],
};
const TIER_LABEL = { A_phu_tu_70: 'Phủ ≥70% nhu cầu', B_phu_45_den_70: 'Phủ 45–70%', C_phu_duoi_45: 'Phủ <45%' };

const hz = (s) => esc(humanize(s));

function renderAdvisorBox(rk, advice) {
  const box = document.getElementById('advisor-box');
  if (!box) return;
  if (rk.ket_luan_an_toan === 'ho_so_chua_du') { box.innerHTML = ''; return; }

  const [verdictText, verdictCls] = VERDICT_UI[rk.ket_luan_an_toan] || [rk.ket_luan_an_toan, 'tag-warn'];
  const ai = advice && advice.ai ? advice.ai : null;
  const aiByCode = {};
  if (ai) (ai.xep_hang || []).forEach((x) => { aiByCode[x.ma_san_pham] = x; });

  const rows = (rk.ranking || []).map((p) => {
    const a = aiByCode[p.ma_san_pham];
    const blockers = p.safety_blockers ? p.safety_blockers.split('|').map((b) => `<code>${hz(b)}</code>`).join(' ') : '<span class="tag tag-pass">Không bị chặn</span>';
    const aiCell = a
      ? `<div>${hz(a.nhan_xet)}</div>${a.rui_ro ? `<div style="color:#92400e;margin-top:4px;"><strong>Rủi ro:</strong> ${hz(a.rui_ro)}</div>` : ''}`
      : '—';
    return `
      <tr>
        <td><strong>${hz(p.hang)}</strong></td>
        <td><code>${hz(p.ma_san_pham)}</code><br><span class="subtext">${hz(p.nha_cung_cap)}</span></td>
        <td>${hz(TIER_LABEL[p.nhom_phu] || p.nhom_phu)}</td>
        <td>${fmtVnd(p.so_tien_tai_tro_vnd)}${p.thieu_von_vnd ? `<br><span class="subtext">Thiếu: ${fmtVnd(p.thieu_von_vnd)}</span>` : ''}</td>
        <td>${fmtVnd(p.chi_phi_uoc_tinh_vnd)}</td>
        <td><strong>${hz(p.diem)}</strong></td>
        <td>${blockers}</td>
        ${ai ? `<td>${aiCell}</td>` : ''}
      </tr>`;
  }).join('');

  const table = rows ? `
    <div class="table-wrap">
      <table class="data-table">
        <thead><tr><th>Hạng</th><th>Gói vay</th><th>Mức phủ</th><th>Số tiền tài trợ</th><th>Chi phí ước tính</th><th>Điểm</th><th>Vấn đề cần xử lý</th>${ai ? '<th>AI nhận xét</th>' : ''}</tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>` : '<p style="margin:8px 0 0;">Không có gói nào để xếp hạng cho hồ sơ này.</p>';

  let aiHtml = '';
  if (advice && !ai) {
    aiHtml = `<div class="alert-card alert-err"><strong>Kết quả AI bị từ chối vì lệch số liệu của hệ thống.</strong> Vui lòng thử lại hoặc dùng bảng xếp hạng ở trên.</div>`;
  } else if (ai) {
    const steps = (ai.giai_phap || []).slice().sort((x, y) => (x.uu_tien || 0) - (y.uu_tien || 0)).map((g) => `
      <li style="margin-bottom:8px;">
        <strong>${hz(g.hanh_dong)}</strong>
        <div class="subtext">Gói mục tiêu: <code>${hz(g.goi_muc_tieu)}</code></div>
        ${g.dieu_kien_can_dat ? `<div>Điều kiện cần đạt: ${hz(g.dieu_kien_can_dat)}</div>` : ''}
      </li>`).join('');
    const REPORT_LABELS = [
      ['chat_luong_ho_so', '1. Chất lượng hồ sơ'],
      ['dong_tien_va_nhu_cau', '2. Dòng tiền 26 tuần & nhu cầu vốn'],
      ['sang_loc_san_pham', '3. Sàng lọc sản phẩm (R01–R10)'],
      ['phuong_an_va_rui_ro', '4. Phương án tài trợ & rủi ro'],
      ['checklist_hanh_dong', '5. Checklist & hành động tiếp theo'],
    ];
    const bc = ai.bao_cao || {};
    const reportHtml = `<div style="margin-top:12px;">${REPORT_LABELS.map(([k, label]) =>
      `<div style="margin-bottom:8px;"><strong>${label}</strong><div>${hz(bc[k])}</div></div>`).join('')}</div>`;
    const verify = (ai.can_rm_xac_minh || []).map((v) => `<li>${hz(v)}</li>`).join('');
    aiHtml = `
      <div class="alert-card alert-ok" style="margin-top:12px;"><strong>Tóm tắt của AI:</strong> ${hz(ai.tom_tat)}</div>
      ${reportHtml}
      ${steps ? `<h4 style="margin:14px 0 6px;">Giải pháp đề xuất</h4><ol style="padding-left:20px;margin:0;">${steps}</ol>` : ''}
      ${verify ? `<h4 style="margin:14px 0 6px;">RM cần xác minh</h4><ul style="padding-left:20px;margin:0;">${verify}</ul>` : ''}
      <p class="subtext" style="margin-top:12px;">Nội dung do AI diễn giải từ số liệu của hệ thống, không phải phê duyệt tín dụng. Quyết định cuối cùng thuộc về chuyên viên.</p>`;
  }

  box.innerHTML = `
    <div class="card-form">
      <div class="flex-between">
        <h4 style="margin:0;">${state.review && state.review.status === 'rm_da_duyet' ? 'Phương án RM đã duyệt' : state.review && state.review.status === 'rm_tu_choi' ? 'Phương án RM đã từ chối' : 'Đề xuất tạm thời (chưa được RM duyệt)'}</h4>
        <span class="tag ${verdictCls}">${hz(verdictText)}</span>
      </div>
      <p class="subtext" style="margin:6px 0 10px;">Xếp theo nhóm mức phủ nhu cầu, rồi theo điểm (chi phí, tiến độ, kỳ hạn). Thứ hạng do hệ thống tính, AI không thay đổi.${rk.risk_appetite ? `<br><strong>${esc(riskAppetiteSummaryLine(rk.risk_appetite))}</strong>` : ''}</p>
      ${(rk.canh_bao_he_thong || []).map((w) => `<div class="alert-card alert-warn" style="margin-bottom:8px;">${hz(w)}</div>`).join('')}
      ${(rk.loi_nhat_quan && rk.loi_nhat_quan.length) ? `<div class="alert-card alert-err">Bảng xếp hạng lệch luật: ${hz(rk.loi_nhat_quan.join('; '))}</div>` : ''}
      ${table}
      <div class="form-actions" style="justify-content:flex-start;gap:10px;margin-top:12px;">
        <button type="button" id="btn-ask-ai" class="btn btn-accent">${ai ? 'Hỏi lại AI' : 'Nhờ AI giải thích & đề xuất giải pháp'}</button>
        <span class="subtext">Lời giải thích AI chỉ để bạn xem, không gửi cho RM. Khi bấm, số liệu tài chính đã ẩn danh sẽ được gửi tới dịch vụ AI bên ngoài (Google Gemini).</span>
      </div>
      ${aiHtml}
    </div>`;
  document.getElementById('btn-ask-ai').addEventListener('click', askAdvisor);
}

async function loadRanking() {
  const box = document.getElementById('advisor-box');
  if (!box) return;
  box.innerHTML = '<div class="empty-state">Đang tải bảng xếp hạng gói vay...</div>';
  try {
    state.ranking = await apiFetch('/api/me/ranking');
    renderAdvisorBox(state.ranking, state.advice || null);
  } catch (err) {
    box.innerHTML = `<div class="alert-card alert-err">${esc(err.message)}</div>`;
  }
}

async function askAdvisor() {
  const btn = document.getElementById('btn-ask-ai');
  btn.disabled = true;
  btn.textContent = 'AI đang phân tích...';
  try {
    const advice = await apiFetch('/api/me/advise', { method: 'POST' });
    state.ranking = advice.engine || state.ranking;
    state.advice = advice;
    renderAdvisorBox(state.ranking, advice);
  } catch (err) {
    showToast(err.message, true);
    btn.disabled = false;
    btn.textContent = 'Nhờ AI giải thích & đề xuất giải pháp';
  }
}

function triggerAnalysis() {
  // Hiện popup đồng ý trước khi chạy phân tích
  document.getElementById('consent-data').checked = false;
  document.getElementById('consent-cic').checked = false;
  document.getElementById('consent-confirm').disabled = true;
  const raSum = document.getElementById('consent-ra-summary');
  if (raSum) {
    raSum.textContent = riskAppetiteSummaryLine(state.riskAppetite);
  }
  document.getElementById('consent-modal').classList.remove('hidden');
}

function closeConsentModal() {
  document.getElementById('consent-modal').classList.add('hidden');
}

async function runAnalysisWithConsent() {
  switchTab('tab-analysis');
  const out = document.getElementById('analysis-output');
  out.innerHTML = `<div class="empty-state">Đang truy vấn hồ sơ <strong>${state.bundle.sme_id}</strong> từ Database và chạy mô hình phân tích (Δ = ${fmtDelta(state.deltaRisk)})...</div>`;
  try {
    const res = await apiFetch('/api/me/analyze', {
      method: 'POST',
      body: JSON.stringify({
        include_simulations: false,
        include_weekly_detail: false,
        save_run: true,
        consent_data_sharing: true,
        consent_cic: true,
        delta_risk: state.deltaRisk,
      }),
    });
    if (res.risk_appetite) renderRiskAppetiteWidget(res.risk_appetite);
    await loadBundle();
    switchTab('tab-analysis');
    renderAnalysisResult(res);
    applyReview(res.review);
    updateHeaderAndDots(state.bundle, res.profile_audit);
    showToast(res.review && res.review.status === 'cho_rm_duyet'
      ? 'Đã gửi phương án cho RM xem xét.'
      : 'Đã hoàn tất phân tích hồ sơ!');
  } catch (err) {
    out.innerHTML = `<div class="alert-card alert-err">${err.message}</div>`;
    showToast(err.message, true);
  }
}

document.addEventListener('DOMContentLoaded', async () => {
  await initMeta();

  // Auth tab switching
  document.querySelectorAll('.auth-tab').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.auth-tab').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      const isLogin = btn.dataset.authTab === 'login';
      document.getElementById('login-form').classList.toggle('hidden', !isLogin);
      document.getElementById('register-form').classList.toggle('hidden', isLogin);
    });
  });

  document.getElementById('login-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    await doLogin(
      document.getElementById('login-username').value,
      document.getElementById('login-password').value
    );
  });

  document.getElementById('register-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      const res = await apiFetch('/api/auth/register', {
        method: 'POST',
        body: JSON.stringify({
          username: document.getElementById('reg-username').value,
          password: document.getElementById('reg-password').value,
          ten_doanh_nghiep: document.getElementById('reg-name').value,
          loai_hinh: document.getElementById('reg-loai-hinh').value,
          ma_nganh: document.getElementById('reg-ma-nganh').value,
          ma_so_thue_gia_lap: document.getElementById('reg-mst').value,
          tinh_thanh: document.getElementById('reg-tinh').value,
        }),
      });
      setSession(res.session_token, 'sme');
      await loadBundle();
      showToast(`Đã tạo tài khoản mới: ${res.sme_id}. Hãy cập nhật hồ sơ của bạn!`);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  const doLogout = async () => {
    await apiFetch('/api/auth/logout', { method: 'POST' }).catch(() => {});
    setSession('');
    showToast('Đã đăng xuất.');
  };
  document.getElementById('btn-logout').addEventListener('click', doLogout);
  document.getElementById('rm-btn-logout').addEventListener('click', doLogout);
  document.getElementById('rm-btn-refresh').addEventListener('click', () => loadRmQueue());
  document.getElementById('rm-filter').addEventListener('change', (e) => {
    state.rm.filter = e.target.value;
    loadRmQueue();
  });

  // Sidebar navigation
  document.querySelectorAll('.nav-item').forEach((btn) => {
    btn.addEventListener('click', () => switchTab(btn.dataset.tab));
  });

  // Form submissions
  document.getElementById('form-profile').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      const res = await apiFetch('/api/me/profile', { method: 'PUT', body: JSON.stringify(readForm('form-profile')) });
      state.bundle.tables.sme_profile = res.sme_profile;
      updateHeaderAndDots(state.bundle, res.profile_audit);
      showToast('Đã lưu Hồ sơ Pháp lý cơ bản!');
    } catch (err) { showToast(err.message, true); }
  });

  document.getElementById('form-financial').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      const res = await apiFetch('/api/me/financial', { method: 'PUT', body: JSON.stringify(readForm('form-financial')) });
      state.bundle.tables.financial_assessment = res.financial_assessment;
      updateHeaderAndDots(state.bundle, res.profile_audit);
      showToast('Đã lưu Chỉ số Tài chính & Thanh khoản!');
    } catch (err) { showToast(err.message, true); }
  });

  document.getElementById('form-credit').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      const res = await apiFetch('/api/me/credit', { method: 'PUT', body: JSON.stringify(readForm('form-credit')) });
      state.bundle.tables.credit_collateral = res.credit_collateral;
      updateHeaderAndDots(state.bundle, res.profile_audit);
      showToast('Đã lưu Thông tin Tín dụng & TSBĐ!');
    } catch (err) { showToast(err.message, true); }
  });

  document.getElementById('btn-gen-weekly').addEventListener('click', async () => {
    const finDate = document.querySelector('#form-financial [name="ngay_danh_gia"]').value || '2026-12-03';
    const openCash = Number(document.querySelector('#form-financial [name="tien_kha_dung_vnd"]').value || 500000000);
    const spikes = document.getElementById('gen-spike-weeks').value
      .split(',')
      .map((s) => parseInt(s.trim(), 10))
      .filter((n) => n >= 1 && n <= 26);
    try {
      const res = await apiFetch('/api/me/weekly-cashflow/generate', {
        method: 'POST',
        body: JSON.stringify({
          ngay_danh_gia: finDate,
          tien_kha_dung_vnd: openCash,
          thu_hang_tuan_vnd: Number(document.getElementById('gen-inflow').value || 0),
          chi_hang_tuan_vnd: Number(document.getElementById('gen-outflow').value || 0),
          tuan_chi_dot_bien: spikes,
          chi_dot_bien_cong_them_vnd: Number(document.getElementById('gen-spike-amt').value || 0),
        }),
      });
      state.weeklyRows = res.rows;
      renderWeeklyTable();
      showToast('Đã tạo khung 26 tuần; hãy kiểm tra và bấm "Lưu toàn bộ 26 tuần".');
    } catch (err) { showToast(err.message, true); }
  });

  document.getElementById('btn-save-weekly').addEventListener('click', async () => {
    try {
      const res = await apiFetch('/api/me/weekly-cashflow', {
        method: 'PUT',
        body: JSON.stringify({ rows: state.weeklyRows }),
      });
      state.weeklyRows = res.weekly_cashflow_forecasts;
      renderWeeklyTable();
      updateHeaderAndDots(state.bundle, res.profile_audit);
      showToast('Đã lưu Dự báo dòng tiền 26 tuần!');
    } catch (err) { showToast(err.message, true); }
  });

  document.getElementById('btn-add-ar').addEventListener('click', () => {
    const nextIdx = state.arRows.length + 1;
    state.arRows.push({
      invoice_id: `AR-${state.bundle.sme_id}-${String(nextIdx).padStart(4, '0')}`,
      ten_khach_hang: '',
      phan_loai_khach: 'doanh_nghiep',
      ngay_thu_du_kien: '2027-02-10',
      con_lai_vnd: 500000000,
      gia_tri_vnd: 500000000,
      trang_thai: 'chua_den_han',
      xac_nhan_cong_no: 1,
      bo_chung_tu_xuat: 0,
    });
    renderArTable();
  });

  document.getElementById('btn-save-ar').addEventListener('click', async () => {
    try {
      const res = await apiFetch('/api/me/accounts-receivable', {
        method: 'PUT',
        body: JSON.stringify({ rows: state.arRows, replace: true }),
      });
      state.arRows = res.accounts_receivable;
      renderArTable();
      updateHeaderAndDots(state.bundle, res.profile_audit);
      showToast('Đã lưu danh sách Công nợ phải thu!');
    } catch (err) { showToast(err.message, true); }
  });

  document.getElementById('btn-add-ap').addEventListener('click', () => {
    const nextIdx = state.apRows.length + 1;
    state.apRows.push({
      bill_id: `AP-${state.bundle.sme_id}-${String(nextIdx).padStart(4, '0')}`,
      ten_nha_cung_cap: '',
      han_thanh_toan: '2027-01-25',
      gia_tri_vnd: 400000000,
      da_tra_vnd: 0,
      con_lai_vnd: 400000000,
      trang_thai: 'chua_den_han',
    });
    renderApTable();
  });

  document.getElementById('btn-save-ap').addEventListener('click', async () => {
    try {
      const res = await apiFetch('/api/me/accounts-payable', {
        method: 'PUT',
        body: JSON.stringify({ rows: state.apRows, replace: true }),
      });
      state.apRows = res.accounts_payable;
      renderApTable();
      updateHeaderAndDots(state.bundle, res.profile_audit);
      showToast('Đã lưu danh sách Công nợ phải trả!');
    } catch (err) { showToast(err.message, true); }
  });

  // Khẩu vị rủi ro (1-NN TF-IDF & Thanh trượt Δ)
  const raInput = document.getElementById('ra-chat-input');
  const submitRaChat = () => {
    const msg = (raInput.value || '').trim();
    if (!msg) return;
    updateRiskAppetite({ message: msg });
  };
  document.getElementById('btn-ra-send').addEventListener('click', submitRaChat);
  raInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); submitRaChat(); }
  });
  document.querySelectorAll('#ra-sample-chips [data-ra-msg]').forEach((chip) => {
    chip.addEventListener('click', () => {
      raInput.value = chip.dataset.raMsg;
      updateRiskAppetite({ message: chip.dataset.raMsg });
    });
  });
  document.querySelectorAll('[data-ra-preset]').forEach((btn) => {
    btn.addEventListener('click', () => {
      renderRiskAppetiteWidget(null, false);
      updateRiskAppetite({ delta_risk: Number(btn.dataset.raPreset) });
    });
  });
  document.getElementById('ra-slider').addEventListener('change', (e) => {
    renderRiskAppetiteWidget(null, false);
    updateRiskAppetite({ delta_risk: Number(e.target.value) });
  });

  document.getElementById('btn-add-order').addEventListener('click', () => {
    const nextIdx = state.orderRows.length + 1;
    state.orderRows.push({
      order_id: `DH-${state.bundle.sme_id}-${String(nextIdx).padStart(2, '0')}`,
      ten_khach_hang: '',
      ngay_thu_tien_du_kien: '2027-03-01',
      gia_tri_hop_dong_vnd: 1000000000,
      chi_phi_thuc_hien_vnd: 750000000,
      da_tam_ung_vnd: 0,
      trang_thai: 'da_ky_chua_giao',
      la_nguon_tai_tro_don_hang: 1,
    });
    renderOrdersTable();
  });

  document.getElementById('btn-save-orders').addEventListener('click', async () => {
    try {
      const res = await apiFetch('/api/me/sales-orders', {
        method: 'PUT',
        body: JSON.stringify({ rows: state.orderRows, replace: true }),
      });
      state.orderRows = res.sales_orders;
      renderOrdersTable();
      updateHeaderAndDots(state.bundle, res.profile_audit);
      showToast('Đã lưu danh sách Đơn hàng!');
    } catch (err) { showToast(err.message, true); }
  });

  document.getElementById('btn-save-docs').addEventListener('click', async () => {
    try {
      const res = await apiFetch('/api/me/credit-files', {
        method: 'PUT',
        body: JSON.stringify({ rows: state.docRows }),
      });
      state.docRows = res.credit_file_items;
      renderDocsList();
      updateHeaderAndDots(state.bundle, res.profile_audit);
      showToast('Đã lưu trạng thái Giấy tờ pháp lý!');
    } catch (err) { showToast(err.message, true); }
  });

  document.getElementById('btn-run-analyze').addEventListener('click', triggerAnalysis);
  document.getElementById('btn-run-analyze-top').addEventListener('click', triggerAnalysis);

  const consentData = document.getElementById('consent-data');
  const consentCic = document.getElementById('consent-cic');
  const consentConfirm = document.getElementById('consent-confirm');
  const syncConsent = () => { consentConfirm.disabled = !(consentData.checked && consentCic.checked); };
  consentData.addEventListener('change', syncConsent);
  consentCic.addEventListener('change', syncConsent);
  document.getElementById('consent-cancel').addEventListener('click', closeConsentModal);
  consentConfirm.addEventListener('click', () => {
    if (consentConfirm.disabled) return;
    closeConsentModal();
    runAnalysisWithConsent();
  });

  // Restore session if token exists
  if (state.token) {
    try {
      setSession(state.token, state.role);
      if (state.role === 'rm') await loadRmPortal();
      else await loadBundle();
    } catch {
      setSession('');
    }
  }
});

// ---------- Doanh nghiệp: trạng thái RM duyệt ----------
const fmtTime = (iso) => {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('vi-VN');
};

function stopReviewPolling() {
  if (state.reviewTimer) clearInterval(state.reviewTimer);
  state.reviewTimer = null;
}

function applyReview(review) {
  const box = document.getElementById('review-box');
  if (!box) return;
  stopReviewPolling();
  if (!state.review || !review || state.review.submitted_at !== review.submitted_at) state.advice = null;
  state.review = review || { status: 'chua_gui' };
  const pkgBox = '<div id="advisor-box"></div>';
  const st = state.review.status;
  const note = state.review.ghi_chu_gui_sme
    ? `<div class="rm-note-box"><strong>Ghi chú của RM${state.review.rm_ho_ten ? ` (${esc(state.review.rm_ho_ten)})` : ''}:</strong><br>${esc(state.review.ghi_chu_gui_sme)}</div>`
    : '';

  if (st === 'cho_rm_duyet') {
    box.innerHTML = `
      <div class="review-wait" role="status" aria-live="polite">
        <div class="wait-orbit"><div class="ring"></div><div class="ring ring-2"></div><div class="core"></div></div>
        <div class="wait-text">
          <h4>Đang chờ chuyên viên ngân hàng (RM) duyệt phương án</h4>
          <p>Các phương án bên dưới là <strong>đề xuất tạm thời</strong>, đã gửi RM lúc ${esc(fmtTime(state.review.submitted_at))} và có thể thay đổi sau khi RM xem xét. Trong lúc chờ, bạn vẫn có thể cập nhật hồ sơ.</p>
          <div class="wait-dots"><span></span><span></span><span></span></div>
          <div class="wait-bar"></div>
        </div>
      </div>${pkgBox}`;
    state.reviewTimer = setInterval(() => refreshReview(false), 5000);
  } else if (st === 'rm_da_duyet') {
    box.innerHTML = `
      <div class="alert-card alert-ok">
        <strong>RM đã duyệt phương án</strong> lúc ${esc(fmtTime(state.review.decided_at))}.
        <span class="subtext" style="display:block;margin-top:4px;">Đây là đề xuất để tiếp tục thẩm định, chưa phải cam kết cho vay.</span>
        ${note}
      </div>${pkgBox}`;
  } else if (st === 'can_bo_sung_ho_so') {
    box.innerHTML = `
      <div class="alert-card alert-warn">
        <strong>RM đề nghị bổ sung hồ sơ</strong> (${esc(fmtTime(state.review.decided_at))}). Sau khi cập nhật, bấm Phân tích để gửi lại. Các phương án bên dưới chưa được duyệt.
        ${note}
      </div>${pkgBox}`;
  } else if (st === 'rm_tu_choi') {
    box.innerHTML = `
      <div class="alert-card alert-err">
        <strong>RM đã từ chối phương án này</strong> (${esc(fmtTime(state.review.decided_at))}). Bạn có thể cải thiện hồ sơ rồi bấm Phân tích để gửi lại.
        ${note || '<div class="subtext" style="margin-top:6px;">RM không ghi lý do.</div>'}
      </div>${pkgBox}`;
  } else {
    box.innerHTML = '';
    return;
  }
  loadRanking();
}
async function refreshReview(force) {
  try {
    const r = await apiFetch('/api/me/review');
    const prev = state.review;
    const changed = !prev || r.status !== prev.status || r.submitted_at !== prev.submitted_at;
    if (force || changed) {
      applyReview(r);
      if (!force && prev && prev.status === 'cho_rm_duyet' && r.status !== 'cho_rm_duyet') {
        showToast('RM đã phản hồi hồ sơ của bạn!');
      }
    }
  } catch { /* lỗi mạng tạm thời: lần kiểm tra sau sẽ thử lại */ }
}

// ---------- Cổng RM ----------
const REVIEW_TAG = {
  cho_rm_duyet: ['Chờ duyệt', 'tag-warn'],
  rm_da_duyet: ['Đã duyệt', 'tag-pass'],
  can_bo_sung_ho_so: ['Yêu cầu bổ sung', 'tag-warn'],
  rm_tu_choi: ['Đã từ chối', 'tag-fail'],
};
const NOTE_TEMPLATES = {
  duyet: 'Đề nghị Quý doanh nghiệp chuẩn bị bản gốc các chứng từ đã kê khai để chuyên viên đối chiếu khi làm việc trực tiếp.',
  bo_sung: 'Đề nghị bổ sung: [nêu giấy tờ/số liệu cần bổ sung]. Sau khi cập nhật hồ sơ, vui lòng bấm Phân tích để gửi lại.',
  tu_choi: 'Hồ sơ hiện chưa đáp ứng điều kiện vì: [nêu lý do]. Quý doanh nghiệp có thể cải thiện các điểm trên và gửi lại hồ sơ.',
};

const tagHtml = (status) => {
  const [text, cls] = REVIEW_TAG[status] || [status, 'tag-warn'];
  return `<span class="tag ${cls}">${esc(text)}</span>`;
};

async function loadRmPortal() {
  const me = await apiFetch('/api/rm/me');
  document.getElementById('rm-name').textContent = me.ho_ten || me.username;
  document.getElementById('rm-username').textContent = me.username;
  state.rm.selected = null;
  state.rm.detail = null;
  document.getElementById('rm-detail').innerHTML = '<div class="empty-state">Chọn một hồ sơ trong danh sách bên trái để xem phương án và quyết định.</div>';
  const sug = await apiFetch('/api/rm/chat/suggestions').catch(() => ({ items: [] }));
  state.rm.suggestions = sug.items;
  await loadRmQueue();
}

async function loadRmQueue() {
  const list = document.getElementById('rm-queue-list');
  try {
    const q = state.rm.filter ? `?status=${encodeURIComponent(state.rm.filter)}` : '';
    const res = await apiFetch(`/api/rm/queue${q}`);
    state.rm.items = res.items;
    if (!res.items.length) {
      list.innerHTML = '<div class="empty-state">Chưa có hồ sơ nào.</div>';
      return;
    }
    list.innerHTML = res.items.map((it) => `
      <button type="button" class="rm-queue-item ${state.rm.selected === it.sme_id ? 'active' : ''}" data-sme="${esc(it.sme_id)}">
        <span class="q-name">${esc(it.ten_doanh_nghiep)}</span>
        <span class="q-meta">${esc(it.sme_id)} • gửi ${esc(fmtTime(it.submitted_at))}</span>
        ${tagHtml(it.status)}
      </button>`).join('');
    list.querySelectorAll('.rm-queue-item').forEach((b) => b.addEventListener('click', () => openRmCase(b.dataset.sme)));
  } catch (err) {
    list.innerHTML = `<div class="alert-card alert-err">${esc(err.message)}</div>`;
  }
}

async function openRmCase(smeId) {
  try {
    state.rm.selected = smeId;
    state.rm.chat = [];
    state.rm.detail = await apiFetch(`/api/rm/cases/${encodeURIComponent(smeId)}`);
    renderRmDetail();
    document.querySelectorAll('.rm-queue-item').forEach((b) => b.classList.toggle('active', b.dataset.sme === smeId));
  } catch (err) { showToast(err.message, true); }
}

function renderRmDetail() {
  const rv = state.rm.detail;
  const d = rv.snapshot;
  const cf = d.cashflow || {};
  const [verdictText, verdictCls] = VERDICT_UI[d.ket_luan_an_toan] || [d.ket_luan_an_toan, 'tag-warn'];
  const rows = (d.ranking || []).map((p) => `
    <tr>
      <td><strong>${esc(p.hang)}</strong></td>
      <td><code>${esc(p.ma_san_pham)}</code><br><span class="subtext">${esc(p.nha_cung_cap)}</span></td>
      <td>${esc(TIER_LABEL[p.nhom_phu] || p.nhom_phu)}<br><span class="subtext">Phủ ${(Number(p.ty_le_dap_ung) * 100).toFixed(0)}%</span></td>
      <td>${fmtVnd(p.so_tien_tai_tro_vnd)}</td>
      <td>${fmtVnd(p.chi_phi_uoc_tinh_vnd)}</td>
      <td><strong>${esc(p.diem)}</strong></td>
      <td>${p.stress_risk ? '<span class="tag tag-warn">Có rủi ro</span>' : '<span class="tag tag-pass">Ổn</span>'}</td>
      <td>${blockersHtml(p.safety_blockers)}</td>
    </tr>`).join('');
  const rej = (d.rejected_eligibility || []).slice(0, 15).map((r) => `
    <tr><td><code>${esc(r.ma_san_pham)}</code></td><td>${esc(r.rule_dau_tien)}: ${esc(ruleText(r.rule_dau_tien))}</td><td>${esc(r.tat_ca_ly_do || '')}</td></tr>`).join('');
  const audit = d.profile_audit || {};
  const warns = [...(audit.missing_critical_items || []).map((m) => `${m.label}: ${m.impact}`), ...(audit.weakness_and_warning_items || []).map((w) => w.message)];
  const cred = d.ho_so_tin_dung || {};

  const info = `
    <div class="card-form">
      <div class="flex-between">
        <div>
          <h3 style="margin:0;">${esc(d.ten_doanh_nghiep || rv.sme_id)}</h3>
          <span class="subtext">${esc(rv.sme_id)} • gửi lúc ${esc(fmtTime(rv.submitted_at))}</span>
        </div>
        <div>${tagHtml(rv.status)} <span class="tag ${verdictCls}">${esc(verdictText)}</span></div>
      </div>
      ${(d.canh_bao_he_thong || []).map((w) => `<div class="alert-card alert-warn" style="margin-top:8px;">${hz(w)}</div>`).join('')}
      <div class="kpi-grid" style="margin-top:12px;">
        <div class="kpi-box"><div class="kpi-label">Nhu cầu vốn</div><div class="kpi-val">${fmtVnd(d.nhu_cau_von_vnd)}</div></div>
        <div class="kpi-box"><div class="kpi-label">Đáy dòng tiền</div><div class="kpi-val ${cf.so_du_thap_nhat_vnd < 0 ? 'num-neg' : ''}">${fmtVnd(cf.so_du_thap_nhat_vnd)}<br><span class="subtext">Tuần ${esc(cf.tuan_so_du_thap_nhat ?? '—')}</span></div></div>
        <div class="kpi-box"><div class="kpi-label">Mức an toàn</div><div class="kpi-val">${fmtVnd(d.muc_an_toan_vnd)}</div></div>
        <div class="kpi-box"><div class="kpi-label">CIC / nợ quá hạn</div><div class="kpi-val">${cred.nhom_no_cic ?? '—'} / ${cred.no_qua_han === 1 || cred.no_qua_han === '1' ? 'Có' : 'Không'}</div></div>
      </div>
      ${d.risk_appetite ? `<div class="notice-info" style="margin:12px 0 0;"><strong>${esc(riskAppetiteSummaryLine(d.risk_appetite))}</strong></div>` : ''}
    </div>
    <div class="card-form">
      <h4 style="margin:0 0 8px;">Top ${(d.ranking || []).length} phương án hệ thống chọn (trên ${esc(d.so_goi_xep_hang ?? (d.ranking || []).length)} gói hợp lệ)</h4>
      ${rows ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>Hạng</th><th>Gói</th><th>Nhóm phủ</th><th>Số tiền</th><th>Chi phí</th><th>Điểm</th><th>Stress test</th><th>Vấn đề cần xử lý</th></tr></thead><tbody>${rows}</tbody></table></div>` : '<p style="margin:0;">Không có gói nào để xếp hạng.</p>'}
    </div>
    ${warns.length ? `<div class="alert-card alert-warn"><strong>Hồ sơ hoàn thiện ${esc(audit.completeness_pct)}%, điểm cần lưu ý:</strong><ul style="margin:6px 0 0;padding-left:20px;">${warns.map((w) => `<li>${esc(w)}</li>`).join('')}</ul></div>` : ''}
    ${rej ? `<div class="card-form"><h4 style="margin:0 0 8px;">Gói bị loại theo điều kiện sản phẩm</h4><div class="table-wrap"><table class="data-table"><thead><tr><th>Gói</th><th>Quy tắc đầu tiên</th><th>Chi tiết</th></tr></thead><tbody>${rej}</tbody></table></div></div>` : ''}`;

  const pending = rv.status === 'cho_rm_duyet';
  const decision = pending ? `
    <div class="card-form rm-decision">
      <h4 style="margin:0 0 8px;">Quyết định của RM</h4>
      <div class="field">
        <label>Lý do / ghi chú gửi doanh nghiệp <span class="subtext">(doanh nghiệp sẽ thấy; bắt buộc khi từ chối hoặc yêu cầu bổ sung)</span></label>
        <textarea id="rm-note-sme" rows="4" maxlength="2000" placeholder="Ví dụ: Đề nghị bổ sung sao kê 12 tháng gần nhất..."></textarea>
        <div class="chip-row">
          <button type="button" class="chip" data-tpl="duyet">Mẫu: dặn chuẩn bị chứng từ</button>
          <button type="button" class="chip" data-tpl="bo_sung">Mẫu: yêu cầu bổ sung</button>
          <button type="button" class="chip" data-tpl="tu_choi">Mẫu: lý do từ chối</button>
        </div>
      </div>
      <div class="field">
        <label>Ghi chú nội bộ <span class="subtext">(chỉ RM thấy)</span></label>
        <textarea id="rm-note-internal" rows="2" maxlength="2000"></textarea>
      </div>
      <div class="actions">
        <button type="button" class="btn btn-accent" data-decision="duyet">Duyệt và gửi doanh nghiệp</button>
        <button type="button" class="btn btn-warn" data-decision="bo_sung">Yêu cầu bổ sung</button>
        <button type="button" class="btn btn-danger" data-decision="tu_choi">Từ chối</button>
      </div>
    </div>` : `
    <div class="card-form">
      <h4 style="margin:0 0 8px;">Kết quả xử lý ${tagHtml(rv.status)}</h4>
      <p class="subtext" style="margin:0;">${esc(rv.rm_ho_ten || rv.rm_username)} • ${esc(fmtTime(rv.decided_at))}</p>
      ${rv.ghi_chu_gui_sme ? `<div class="rm-note-box"><strong>Gửi doanh nghiệp:</strong><br>${esc(rv.ghi_chu_gui_sme)}</div>` : ''}
      ${rv.ghi_chu_noi_bo ? `<div class="rm-note-box"><strong>Nội bộ:</strong><br>${esc(rv.ghi_chu_noi_bo)}</div>` : ''}
    </div>`;

  const chat = `
    <div class="card-form chat-panel">
      <h4 style="margin:0;">Trợ lý nghiệp vụ</h4>
      <span class="subtext">Trả lời dựa trên số liệu của hồ sơ này. Quyết định cuối cùng thuộc về RM.</span>
      <div class="chip-row" id="chat-suggestions">
        ${state.rm.suggestions.map((s) => `<button type="button" class="chip" data-q="${esc(s.cau_hoi)}">${esc(s.cau_hoi)}</button>`).join('')}
      </div>
      <div class="chat-log" id="chat-log"></div>
      <div class="chat-input">
        <textarea id="chat-text" rows="2" maxlength="1000" placeholder="Hỏi về xếp hạng, điều kiện bị loại, dòng tiền, hồ sơ, hoặc giả sử thay đổi số liệu..."></textarea>
        <button type="button" class="btn btn-primary" id="chat-send">Gửi</button>
      </div>
    </div>`;

  document.getElementById('rm-detail').innerHTML = `<div class="rm-grid"><div style="display:flex;flex-direction:column;gap:16px;min-width:0;">${info}</div><div style="display:flex;flex-direction:column;gap:16px;">${decision}${chat}</div></div>`;

  document.querySelectorAll('.rm-decision [data-tpl]').forEach((b) => b.addEventListener('click', () => {
    document.getElementById('rm-note-sme').value = NOTE_TEMPLATES[b.dataset.tpl];
  }));
  document.querySelectorAll('.rm-decision [data-decision]').forEach((b) => b.addEventListener('click', () => submitDecision(b.dataset.decision)));
  document.querySelectorAll('#chat-suggestions [data-q]').forEach((b) => b.addEventListener('click', () => sendChat(b.dataset.q)));
  document.getElementById('chat-send').addEventListener('click', () => sendChat());
  document.getElementById('chat-text').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendChat(); }
  });
}

const DECISION_LABEL = { duyet: 'DUYỆT', bo_sung: 'YÊU CẦU BỔ SUNG', tu_choi: 'TỪ CHỐI' };

async function submitDecision(decision) {
  const rv = state.rm.detail;
  const noteSme = document.getElementById('rm-note-sme').value.trim();
  if ((decision === 'tu_choi' || decision === 'bo_sung') && noteSme.length < 5) {
    showToast('Vui lòng nhập lý do gửi doanh nghiệp (tối thiểu 5 ký tự).', true);
    return;
  }
  if (!window.confirm(`Xác nhận ${DECISION_LABEL[decision]} hồ sơ ${rv.sme_id}?`)) return;
  try {
    state.rm.detail = await apiFetch(`/api/rm/cases/${encodeURIComponent(rv.sme_id)}/decision`, {
      method: 'POST',
      body: JSON.stringify({
        review_id: rv.review_id,
        submitted_at: rv.submitted_at,
        decision,
        ghi_chu_gui_sme: noteSme,
        ghi_chu_noi_bo: document.getElementById('rm-note-internal').value.trim(),
      }),
    });
    renderRmDetail();
    loadRmQueue();
    showToast('Đã gửi kết quả cho doanh nghiệp.');
  } catch (err) { showToast(err.message, true); }
}

// Định dạng câu trả lời chatbot: **đậm**, gạch đầu dòng, xuống dòng (đã escape HTML trước).
function chatHtml(text) {
  const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  const out = [];
  let list = false;
  String(text).split('\n').forEach((line) => {
    if (/^\s*- /.test(line)) {
      if (!list) { out.push('<ul>'); list = true; }
      out.push(`<li>${inline(line.replace(/^\s*- /, ''))}</li>`);
    } else {
      if (list) { out.push('</ul>'); list = false; }
      out.push(line.trim() ? `<div>${inline(line)}</div>` : '<div style="height:6px;"></div>');
    }
  });
  if (list) out.push('</ul>');
  return out.join('');
}

function appendChat(role, html, extraNode) {
  const log = document.getElementById('chat-log');
  const el = document.createElement('div');
  el.className = `chat-msg ${role}`;
  el.innerHTML = html;
  if (extraNode) el.appendChild(extraNode);
  log.appendChild(el);
  log.scrollTop = log.scrollHeight;
  return el;
}

async function sendChat(preset) {
  const input = document.getElementById('chat-text');
  const message = (preset || input.value).trim();
  if (!message) return;
  input.value = '';
  const history = state.rm.chat.slice(-6);
  state.rm.chat.push({ role: 'user', text: message });
  appendChat('user', esc(message));
  const pending = appendChat('bot', '<em>Đang soạn câu trả lời...</em>');
  const sendBtn = document.getElementById('chat-send');
  sendBtn.disabled = true;
  try {
    const res = await apiFetch(`/api/rm/cases/${encodeURIComponent(state.rm.selected)}/chat`, {
      method: 'POST',
      body: JSON.stringify({ message, history }),
    });
    state.rm.chat.push({ role: 'assistant', text: res.tra_loi });
    const src = {
      soan_san: 'Đáp án soạn sẵn',
      ai: 'AI diễn giải từ số liệu hệ thống',
      whatif_ai: 'Tính thử giả định (Engine + AI)',
      whatif_engine: 'Tính thử giả định (Engine tất định)',
      he_thong: 'Thông báo hệ thống',
    }[res.nguon] || '';
    const verify = (res.can_xac_minh || []).length
      ? `<div style="margin-top:6px;"><strong>RM cần kiểm tra:</strong><ul>${res.can_xac_minh.map((v) => `<li>${esc(v)}</li>`).join('')}</ul></div>` : '';
    pending.innerHTML = `${chatHtml(res.tra_loi)}${verify}<span class="src">${esc(src)}</span>`;
    if (res.ban_nhap_ghi_chu && document.getElementById('rm-note-sme')) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'chip';
      btn.textContent = 'Chèn vào ghi chú gửi doanh nghiệp';
      btn.addEventListener('click', () => { document.getElementById('rm-note-sme').value = res.ban_nhap_ghi_chu; });
      pending.appendChild(btn);
    }
  } catch (err) {
    pending.innerHTML = `<span style="color:#991b1b;">${esc(err.message)}</span>`;
  } finally {
    sendBtn.disabled = false;
  }
}
