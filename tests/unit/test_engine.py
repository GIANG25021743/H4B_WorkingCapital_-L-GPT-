import unittest
from core.engine import *
class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases={x['case_id']:x for x in read(D/'working_capital_cases.csv')}; cls.products={x['ma_san_pham']:x for x in read(D/'financing_products.csv')}; cls.weekly=groups(read(D/'weekly_cashflow_forecast.csv'))
    def setUp(self): self.c=dict(self.cases['SME0009']); self.p=dict(self.products['P-VPB-REV'])
    def rules(self): return {r for r,_ in eligibility(self.c,self.p)}
    def test_R01_scope(self): self.p=self.products['P-VPB-HKD']; self.assertIn('R01',self.rules())
    def test_R01_segment(self): self.c['loai_hinh']='Hộ kinh doanh'; self.assertIn('R01',self.rules())
    def test_R02_overdue(self): self.c['no_qua_han']='1'; self.assertIn('R02',self.rules())
    def test_R02_cic(self): self.c['nhom_no_cic']='3'; self.assertIn('R02',self.rules())
    def test_R03_month(self): self.c['so_thang_hoat_dong']='23'; self.assertIn('R03',self.rules())
    def test_R03_year(self): self.c['so_nam_hoat_dong']='1'; self.assertIn('R03',self.rules())
    def test_R04_revenue(self): self.c['doanh_thu_12_thang_vnd']='0'; self.assertIn('R04',self.rules())
    def test_R05_sector(self): self.p=self.products['P-AGR-SEA']; self.assertIn('R05',self.rules())
    def test_R06_einvoice(self): self.p=self.products['P-VPB-OD-HDDT']; self.c['co_hoa_don_dien_tu']='0'; self.assertIn('R06',self.rules())
    def test_R06_main_bank(self): self.p=self.products['P-VPB-LIMIT']; self.assertIn('R06',self.rules())
    def test_R07_chain(self): self.p=self.products['P-CTG-SCF']; self.assertIn('R07',self.rules())
    def test_R08_hard(self): self.p=self.products['P-VCB-OD']; self.assertIn('R08',self.rules())
    def test_R08_inventory(self): self.p=self.products['P-MB-WC']; self.c.update(loai_tsbd='khong',gia_tri_tsbd_vnd='0'); self.assertIn('R08',self.rules())
    def test_R08_agri(self): self.p=self.products['P-AGR-SEA']; self.assertIn('R08',self.rules())
    def test_R09_source(self): self.p=self.products['P-BIDV-FACT']; self.assertIn('R09',self.rules())
    def test_R09_marketplace(self): self.p=self.products['P-TCB-OD']; self.c['doanh_thu_san_cho_ve_vnd']='1'; self.assertIn('R09',self.rules())
    def test_R10_threshold(self):
        self.c.update(loai_tsbd='khong',gia_tri_tsbd_vnd='0',nhom_no_cic='1',doanh_thu_12_thang_vnd='19999999999'); self.assertIn('R10',self.rules()); self.c['doanh_thu_12_thang_vnd']='20000000000'; self.assertNotIn('R10',self.rules())
    def test_zero_need_eligibility_independent(self):
        c=self.cases['SME1350']; s,_=forecast(c,self.weekly[c['sme_id']]); self.assertEqual(s['nhu_cau_von_btc_vnd'],0); self.assertFalse(eligibility(c,self.products['P-VPB-HKD']))
    def test_structural(self):
        c=self.cases['SME0007']; s,_=forecast(c,self.weekly[c['sme_id']]); self.assertEqual(s['thieu_hut_co_cau'],1)
    def test_missing_week(self):
        with self.assertRaises(ValueError): forecast(self.c,self.weekly[self.c['sme_id']][:-1])
    def test_duplicate_week(self):
        rows=self.weekly[self.c['sme_id']]; self.assertEqual(len(rows),26)
        with self.assertRaises(ValueError): forecast(self.c,rows[:-1]+[rows[0]])
    def test_brd_buffer_only(self):
        c=self.cases['SME0119']; s,_=forecast(c,self.weekly[c['sme_id']]); self.assertEqual(s['tham_hut_thuc_te_vnd'],0); self.assertEqual(s['nhu_cau_von_brd25_vnd'],308158000)
if __name__=='__main__': unittest.main()
