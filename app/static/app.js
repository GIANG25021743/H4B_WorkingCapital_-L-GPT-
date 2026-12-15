const state = {
  token: localStorage.getItem('wc_session_token') || '',
  meta: null,
  bundle: null,
  weeklyRows: [],
  arRows: [],
  orderRows: [],
  docRows: [],
};

const fmtVnd = (n) => {
  if (n === null || n === undefined || n === '') return '—';
  return Number(n).toLocaleString('vi-VN') + ' đ';
};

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

function setSession(token) {
  state.token = token || '';
  if (state.token) localStorage.setItem('wc_session_token', state.token);
  else localStorage.removeItem('wc_session_token');
  document.getElementById('auth-view').classList.toggle('hidden', Boolean(state.token));
  document.getElementById('portal-view').classList.toggle('hidden', !state.token);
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
  demoWrap.querySelectorAll('.demo-chip').forEach((btn) => {
    btn.addEventListener('click', async () => {
      document.getElementById('login-username').value = btn.dataset.user;
      document.getElementById('login-password').value = btn.dataset.pw;
      await doLogin(btn.dataset.user, btn.dataset.pw);
    });
  });
}

async function doLogin(username, password) {
  try {
    const res = await apiFetch('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    });
    setSession(res.session_token);
    await loadBundle();
    showToast(`Đã đăng nhập: ${res.ten_doanh_nghiep} (${res.sme_id})`);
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
  state.orderRows = data.tables.sales_orders || [];
  state.docRows = data.tables.credit_file_items || [];

  renderWeeklyTable();
  renderArTable();
  renderOrdersTable();
  renderDocsList();
  updateHeaderAndDots(data, data.profile_audit);
}

function renderAnalysisResult(res) {
  const out = document.getElementById('analysis-output');
  const audit = res.profile_audit;
  const rec = res.recommendation_draft;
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

  const decHtml = `
    <div class="card-form">
      <div class="flex-between">
        <h4 style="margin:0;">Kết luận sơ bộ cho RM: <code>${rec.quyet_dinh_so_bo}</code></h4>
        <span class="tag tag-warn">${rec.trang_thai} (Không phải phê duyệt vay)</span>
      </div>
      <div class="grid-3" style="margin-top:12px;">
        <div><strong>Sản phẩm đề xuất:</strong> ${rec.san_pham_de_xuat || '<em>Chưa có phương án đạt toàn bộ cổng an toàn</em>'}</div>
        <div><strong>Số tiền tài trợ dự kiến:</strong> ${rec.so_tien_vnd ? fmtVnd(rec.so_tien_vnd) : '—'}</div>
        <div><strong>Chi phí ước tính:</strong> ${rec.chi_phi_vnd !== '' ? fmtVnd(rec.chi_phi_vnd) : '—'}</div>
      </div>
      <div class="grid-2" style="margin-top:10px;">
        <div><strong>Nguồn trả nợ đối soát:</strong> ${rec.repayment_sources || '—'}</div>
        <div><strong>Rủi ro Stress Test (-5% thu/+5% chi hoặc trễ 14 ngày):</strong> ${rec.stress_risk === 1 ? '<span class="tag tag-warn">Cần biện pháp giảm thiểu rủi ro</span>' : (rec.stress_risk === 0 ? '<span class="tag tag-pass">An toàn</span>' : '—')}</div>
      </div>
      <p style="margin:10px 0 0;"><strong>Khuyến nghị hành động / Phi tín dụng:</strong> ${rec.phuong_an_phi_tin_dung}</p>
      ${rec.ho_so_chung_con_thieu ? `<p style="margin:6px 0 0;color:#92400e;"><strong>Giấy tờ chung còn thiếu:</strong> ${rec.ho_so_chung_con_thieu}</p>` : ''}
      ${rec.product_docs_to_verify ? `<p style="margin:6px 0 0;color:#1e3a8a;"><strong>Chứng từ sản phẩm RM cần xác minh:</strong> ${rec.product_docs_to_verify}</p>` : ''}
    </div>
  `;

  let eligHtml = '';
  const allElig = [...(res.eligibility.eligible_products || []), ...(res.eligibility.rejected_in_scope_products || [])];
  if (allElig.length) {
    eligHtml = `
      <div class="card-form">
        <h4 style="margin:0 0 10px;">Sàng lọc Điều kiện Sản phẩm Phụ lục A (${res.eligibility.eligible_count}/${res.eligibility.in_scope_total} sản phẩm đạt trong phạm vi <code>${res.eligibility.advisory_scope}</code>)</h4>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr><th>Mã SP</th><th>Tên sản phẩm</th><th>Nhà cung cấp</th><th>Kết quả</th><th>Lý do / Quy tắc R01-R10</th></tr>
            </thead>
            <tbody>
              ${allElig.map((e) => `
                <tr>
                  <td><code>${e.ma_san_pham}</code></td>
                  <td>${e.ten_san_pham || ''}</td>
                  <td>${e.nha_cung_cap}</td>
                  <td>${e.phu_hop ? '<span class="tag tag-pass">Đạt hồ sơ</span>' : `<span class="tag tag-fail">Loại (${e.rule_dau_tien})</span>`}</td>
                  <td>${e.tat_ca_ly_do || e.ly_do}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  let evalHtml = '';
  if (res.financing_evaluations && res.financing_evaluations.length) {
    evalHtml = `
      <div class="card-form">
        <h4 style="margin:0 0 10px;">Chi tiết Chấm điểm & Cổng An toàn sau vay</h4>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr><th>Mã SP</th><th>Số tiền (VND)</th><th>Lãi suất</th><th>Chi phí (VND)</th><th>Điểm</th><th>Trạng thái An toàn</th><th>Cờ chặn (Safety Blockers)</th></tr>
            </thead>
            <tbody>
              ${res.financing_evaluations.map((ev) => `
                <tr>
                  <td><code>${ev.ma_san_pham}</code></td>
                  <td>${fmtVnd(ev.so_tien_tai_tro_vnd)}</td>
                  <td>${(Number(ev.lai_suat_nam) * 100).toFixed(2)}%/năm</td>
                  <td>${fmtVnd(ev.chi_phi_uoc_tinh_vnd)}</td>
                  <td><strong>${ev.diem}</strong></td>
                  <td>${ev.dat_danh_gia_so_bo ? '<span class="tag tag-pass">Qua cổng cơ sở</span>' : '<span class="tag tag-fail">Bị chặn</span>'}</td>
                  <td><code>${ev.safety_blockers || 'NONE'}</code></td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  out.innerHTML = auditHtml + kpiHtml + decHtml + evalHtml + eligHtml;
}

async function triggerAnalysis() {
  switchTab('tab-analysis');
  const out = document.getElementById('analysis-output');
  out.innerHTML = `<div class="empty-state">Đang truy vấn hồ sơ <strong>${state.bundle.sme_id}</strong> từ Database và chạy mô hình phân tích...</div>`;
  try {
    const res = await apiFetch('/api/me/analyze', {
      method: 'POST',
      body: JSON.stringify({ include_simulations: false, include_weekly_detail: false, save_run: true }),
    });
    renderAnalysisResult(res);
    updateHeaderAndDots(state.bundle, res.profile_audit);
    showToast('Đã hoàn tất phân tích hồ sơ!');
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
      setSession(res.session_token);
      await loadBundle();
      showToast(`Đã tạo tài khoản mới: ${res.sme_id}. Hãy cập nhật hồ sơ của bạn!`);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  document.getElementById('btn-logout').addEventListener('click', async () => {
    await apiFetch('/api/auth/logout', { method: 'POST' }).catch(() => {});
    setSession('');
    showToast('Đã đăng xuất.');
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
      showToast('Đã lưu Thông tin Tín dụng, CIC & TSBĐ!');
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

  // Restore session if token exists
  if (state.token) {
    try {
      setSession(state.token);
      await loadBundle();
    } catch {
      setSession('');
    }
  }
});
