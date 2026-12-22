import unittest
from core.engine import *
from core.safety import evaluate_safe, simulate, money

class SafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases={x['case_id']:x for x in read(D/'working_capital_cases.csv')}
        cls.products={x['ma_san_pham']:x for x in read(D/'financing_products.csv')}
        cls.weekly=groups(read(D/'weekly_cashflow_forecast.csv')); cls.ar=groups(read(D/'accounts_receivable.csv')); cls.orders=groups(read(D/'sales_orders.csv')); cls.docs=groups(read(D/'credit_file_items.csv'))
    def setUp(self): self.c=dict(self.cases['SME0009']); self.p=dict(self.products['P-MB-WC'])
    def evaluate(self,c=None,p=None):
        c=c or self.c; p=p or self.p; sid=c['sme_id']; s,w=forecast(c,self.weekly[sid]); return evaluate_safe(c,p,s,w,self.ar[sid],self.orders[sid],self.docs[sid])
    def test_harvest_proxy_sme0010(self):
        c=self.cases['SME0010']; p=self.products['P-AGR-SEA']
        e,base,stress,delay=self.evaluate(c,p)
        self.assertEqual(e['repayment_source_total_vnd'],4106911000)
        self.assertEqual(e['dat_danh_gia_so_bo'],1)
        self.assertEqual(e['stress_risk'],1)
        self.assertEqual(e['loan_approved'],0)
        self.assertTrue(eligibility(c,self.products['P-VPB-AGR']))
        self.assertEqual(sum(x['inflow_vnd'] for x in base),sum(n(x,'thu_ky_vong_vnd') for x in self.weekly['SME0010']))
        self.assertEqual(delay,[])
        self.assertEqual(e['delay_simulation_status'],'INSUFFICIENT_DATA')
        self.assertIn('Không đủ dữ liệu',e['delay_simulation_note'])
    def test_harvest_without_increment(self):
        from core.safety import source_pool
        c=self.cases['SME0010']; p=self.products['P-AGR-SEA']; _,w=forecast(c,self.weekly['SME0010'])
        w[18]['thu_ky_vong_vnd']=w[19]['thu_ky_vong_vnd']
        self.assertEqual(source_pool(c,p,[],[],day('2026-12-18'),day('2027-04-08'),'vu_mua:SME0010',w),[])
    def test_invalid_cic_zero(self):
        self.c['nhom_no_cic']='0'
        with self.assertRaises(ValueError): eligibility(self.c,self.p)
    def test_invalid_cic_negative(self):
        self.c['nhom_no_cic']='-1'
        with self.assertRaises(ValueError): eligibility(self.c,self.p)
    def test_invalid_cic_six(self):
        self.c['nhom_no_cic']='6'
        with self.assertRaises(ValueError): eligibility(self.c,self.p)
    def test_unknown_segment(self):
        self.c['loai_hinh']='UNKNOWN'
        with self.assertRaises(ValueError): eligibility(self.c,self.p)
    def test_zero_asset_rev(self):
        self.c.update(gia_tri_tsbd_vnd='0',nhom_no_cic='2')
        with self.assertRaises(ValueError): eligibility(self.c,self.products['P-VPB-REV'])
    def test_boolean(self):
        self.c['no_qua_han']='2'
        with self.assertRaises(ValueError): eligibility(self.c,self.p)
    def test_foreign_week(self):
        w=list(self.weekly['SME0009']); w[0]=dict(w[0],sme_id='SME0008')
        with self.assertRaises(ValueError): forecast(self.c,w)
    def test_negative_inflow(self):
        w=list(self.weekly['SME0009']); w[0]=dict(w[0],thu_ky_vong_vnd='-1000')
        with self.assertRaises(ValueError): forecast(self.c,w)
    def test_negative_outflow(self):
        w=list(self.weekly['SME0009']); w[0]=dict(w[0],chi_ky_vong_vnd='-1000')
        with self.assertRaises(ValueError): forecast(self.c,w)
    def test_missing_amount(self):
        w=list(self.weekly['SME0009']); w[0]=dict(w[0],thu_ky_vong_vnd='')
        with self.assertRaises(ValueError): forecast(self.c,w)
    def test_late_draw(self):
        self.p['so_ngay_giai_ngan']='30'; e,*_=self.evaluate(); self.assertIn('LATE_DISBURSEMENT',e['safety_blockers']); self.assertEqual(e['dat_danh_gia_so_bo'],0)
    def test_tenor(self):
        # SME0009 + P-MB-WC uses 136 days: (1.25x, 1.5x] with maxdays=100 keeps penalty & adds RM note without TENOR_EXCEEDED
        self.p['ky_han_toi_da_ngay']='100'; e,*_=self.evaluate()
        self.assertNotIn('TENOR_EXCEEDED',e['safety_blockers'])
        self.assertEqual(e['baseline_pass'],1)
        self.assertTrue(e['tenor_extension_note'])
        self.assertIn('gia hạn hoặc quay vòng',e['ghi_chu'])
        # > 1.5x with maxdays=80 (136 > 120): blocked consistently in both baseline and safety
        self.p['ky_han_toi_da_ngay']='80'; e2,*_=self.evaluate()
        self.assertIn('TENOR_EXCEEDED',e2['safety_blockers'])
        self.assertIn('BASELINE_REJECTED',e2['safety_blockers'])
        self.assertIn('vuot_1_5_ky_han',e2['ly_do_loai_danh_gia'])
        self.assertEqual(e2['baseline_pass'],0)
        self.assertEqual(e2['dat_danh_gia_so_bo'],0)
        self.assertEqual(e2['tenor_extension_note'],'')
    def test_cost(self):
        e,*_=self.evaluate(); expected=money(Decimal(e['so_tien_tai_tro_vnd'])*(Decimal(e['lai_suat_nam'])*e['so_ngay_su_dung_von']/365+Decimal(e['phi_pct']))); self.assertEqual(e['chi_phi_uoc_tinh_vnd'],expected)
    def test_missing_named_source(self):
        e,*_=self.evaluate(); self.assertIn('NAMED_SOURCE_INSUFFICIENT',e['safety_blockers']); self.assertEqual(e['dat_danh_gia_so_bo'],0)
    def test_factoring(self):
        e,base,stress,delay=self.evaluate(self.cases['SME1091'],self.products['P-VPB-FACT']); self.assertEqual(e['dat_danh_gia_so_bo'],1); self.assertIn('AR-SME1091-0061',e['repayment_sources']); self.assertEqual(e['post_negative_weeks'],0); self.assertEqual(e['post_below_buffer_weeks'],0); self.assertEqual(sum(x['principal_vnd'] for x in base),e['so_tien_tai_tro_vnd']); self.assertEqual(sum(x['interest_and_fee_vnd'] for x in base),e['chi_phi_uoc_tinh_vnd']); self.assertEqual(len(stress),26); self.assertEqual(len(delay),26)
    def test_no_double_count(self):
        c=self.cases['SME1091']; e,base,*_=self.evaluate(c,self.products['P-VPB-FACT']); s,w=forecast(c,self.weekly[c['sme_id']]); self.assertEqual(base[-1]['balance_vnd'],s['so_du_cuoi_tuan_26_vnd']-e['chi_phi_uoc_tinh_vnd']); self.assertEqual(sum(x['inflow_vnd'] for x in base),sum(x['thu_ky_vong_vnd'] for x in w))
    def test_stress_receipt_delay(self):
        e,base,stress,delay=self.evaluate(self.cases['SME1091'],self.products['P-VPB-FACT'])
        self.assertEqual(e['delay_simulation_status'],'SIMULATED')
        self.assertEqual(e['delay_avg_days'],'AR-SME1091-0061:4d')
        self.assertEqual(sum(x['inflow_vnd'] for x in base),sum(x['inflow_vnd'] for x in delay))
        c=self.cases['SME1091']; p=self.products['P-VPB-FACT']; _,w=forecast(c,self.weekly['SME1091'])
        d_delay=simulate(w,day(e['ngay_giai_ngan_gia_dinh']),day(e['ngay_tra_no_tham_chieu']),e['so_tien_tai_tro_vnd'],e['chi_phi_uoc_tinh_vnd'],receipts=[('AR-SME1091-0061',day('2027-01-12'),851412000)],delay_days={'AR-SME1091-0061':14})
        self.assertLess(min(x['balance_vnd'] for x in d_delay),min(x['balance_vnd'] for x in base))
    def test_delay_insufficient_history_no_default_14(self):
        c=self.cases['SME1091']; p=self.products['P-VPB-FACT']; s,w=forecast(c,self.weekly['SME1091'])
        ar_no_hist=[r for r in self.ar['SME1091'] if not (r['customer_id']=='KH-SME1091-01' and r['trang_thai']=='da_thu')]
        e,base,stress,delay=evaluate_safe(c,p,s,w,ar_no_hist,self.orders['SME1091'],self.docs['SME1091'])
        self.assertEqual(delay,[])
        self.assertEqual(e['delay_simulation_status'],'INSUFFICIENT_DATA')
        self.assertEqual(e['stress_delay_min_vnd'],'')
        self.assertIn('Không đủ dữ liệu',e['delay_simulation_note'])
    def test_cross_customer_ar(self):
        s,w=forecast(self.c,self.weekly['SME0009'])
        with self.assertRaises(ValueError): evaluate_safe(self.c,self.p,s,w,self.ar['SME0008'],[],[])
    def test_document_checklist(self):
        e,*_=self.evaluate(self.cases['SME1091'],self.products['P-VPB-FACT']); self.assertIn('Quyền chuyển nhượng',e['product_docs_to_verify']); self.assertEqual(e['document_status'],'CONDITIONAL_DOCUMENTS_REQUIRED'); self.assertEqual(e['loan_approved'],0)
    def test_outside_horizon(self):
        s,w=forecast(self.c,self.weekly['SME0009']); d=day(w[0]['ngay_bat_dau'])
        with self.assertRaises(ValueError): simulate(w,d,d+timedelta(days=365),100,5)
    def test_post_finance_negative_gate(self):
        c=self.cases['SME1305']; e,*_=self.evaluate(c,self.products['P-VPB-HKD']); self.assertEqual(e['dat_danh_gia_so_bo'],0); self.assertIn('POST_FINANCING_NEGATIVE',e['safety_blockers'])
    def test_ineligible_cannot_evaluate(self):
        with self.assertRaises(ValueError): self.evaluate(p=self.products['P-VPB-HKD'])
    def test_product_bad_tenor(self):
        self.p['ky_han_toi_da_ngay']='0'
        with self.assertRaises(ValueError): eligibility(self.c,self.p)
