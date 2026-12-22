"""Optional indicative evaluation, separate from binding eligibility. Supports direct lookup by sme_id from SQLite."""
import argparse, json, sys
from core.engine import *
from decimal import ROUND_HALF_UP
from core.risk_appetite import compute_weights
from core.money import exceeds_multiple

GROUP={'han_muc_san_co':'su_dung_han_muc_san_co','thau_chi':'thau_chi','vay_von_luu_dong':'vay_von_luu_dong','bao_thanh_toan':'bao_thanh_toan','tai_tro_don_hang':'tai_tro_don_hang','tai_tro_chuoi':'tai_tro_chuoi_cung_ung','xuat_khau':'chiet_khau_chung_tu_xuat_khau','nong_nghiep':'vay_thoi_vu_nong_nghiep','tmdt':'ung_von_san_tmdt','fintech':'vay_nong_fintech'}

def evaluate(c,p,s=None,w=None,ar=None,orders=None,db_path=DEFAULT_DB_PATH,delta_risk=0):
    """Compute baseline indicative limit, cost, and score for 1 SME (dict or sme_id) and 1 product (dict or ma_san_pham)."""
    if isinstance(c,str) or any(x is None for x in (s,w,ar,orders)):
        sid=c if isinstance(c,str) else c['sme_id']
        inp=get_sme_bundle(sid,db_path=db_path)['engine_inputs']
        if isinstance(c,str): c=inp['case']
        if ar is None: ar=inp['accounts_receivable']
        if orders is None: orders=inp['sales_orders']
        if s is None or w is None: s,w=forecast(c,inp['weekly'])
    if isinstance(p,str): p=get_product(p,db_path=db_path)

    src=p['nguon_tai_san']; pid=p['ma_san_pham']; need=s['nhu_cau_von_btc_vnd']; now=day(c['ngay_danh_gia']); horizon=day(w[-1]['ngay_ket_thuc']); critical=day(c['ngay_chi_trong_yeu']) if c['ngay_chi_trong_yeu'] else day(w[(s['tuan_thung_muc_an_toan_dau_tien'] or 1)-1]['ngay_bat_dau']); lead=n(p,'so_ngay_giai_ngan'); disb=day(c['whatif_ngay_giai_ngan']) if c.get('whatif_ngay_giai_ngan') else now+timedelta(days=lead)
    if c.get('whatif_ngay_giai_ngan'): lead=max(0,(disb-now).days)
    val=source_value(c,p); cap=n(p,'han_muc_toi_da_vnd')
    if pid=='P-VPB-REV' and c['loai_tsbd'] not in HARD|{'hang_ton'}: cap=min(cap,2_000_000_000)
    if src=='han_muc_hien_huu': cap=val
    max_eligible_amount=min(need,cap,int(Decimal(val)*dec(p,'ty_le_ung_truoc')) if val is not None else need)
    amount=int(c['whatif_so_tien_vay_vnd']) if c.get('whatif_so_tien_vay_vnd') not in (None,'') else max_eligible_amount
    ref=''; repayment=None; note=''; source_kind=''
    # Source-backed dates: choose an exact matching designated amount if available; otherwise do not invent a match.
    if src in {'khoan_phai_thu','chuoi_cung_ung','chung_tu_xuat','san_tmdt'}:
        pool=[x for x in ar if n(x,'con_lai_vnd')>0 and x['ngay_thu_du_kien'] and day(x['ngay_thu_du_kien'])>=disb]
        if src in {'khoan_phai_thu','chuoi_cung_ung'}: pool=[x for x in pool if n(x,'xac_nhan_cong_no') and x['phan_loai_khach']!='san_tmdt']
        if src=='chung_tu_xuat': pool=[x for x in pool if n(x,'bo_chung_tu_xuat')]
        if src=='san_tmdt': pool=[x for x in pool if x['phan_loai_khach']=='san_tmdt']
        exact=[x for x in pool if n(x,'con_lai_vnd')==val]
        if exact:
            a=max(exact,key=lambda x:x['ngay_thu_du_kien']); ref=a['invoice_id']; repayment=day(a['ngay_thu_du_kien']); source_kind='hoa_don_khop_gia_tri'
        else:
            note='Chưa đối soát được nguồn cụ thể khớp giá trị case; RM xác minh trước khi tư vấn.'
    elif src=='don_hang':
        exact=[x for x in orders if n(x,'la_nguon_tai_tro_don_hang') and n(x,'chi_phi_thuc_hien_vnd')==val and x['ngay_thu_tien_du_kien'] and day(x['ngay_thu_tien_du_kien'])>=disb]
        if exact:
            a=max(exact,key=lambda x:x['ngay_thu_tien_du_kien']); ref=a['order_id']; repayment=day(a['ngay_thu_tien_du_kien']); source_kind='don_hang_khop_gia_tri'
        else: note='Chưa đối soát được đơn hàng cụ thể.'
    elif src=='nong_san':
        if c['ngay_thu_vu_du_kien']: repayment=day(c['ngay_thu_vu_du_kien']); ref='vu_mua:'+c['sme_id']; source_kind='vu_mua'
        else: note='Thiếu ngày thu vụ mùa.'
    else:
        if s['ngay_phuc_hoi_muc_an_toan']: repayment=day(s['ngay_phuc_hoi_muc_an_toan']); ref='weekly_cashflow_forecast:tuan_'+str(s['tuan_phuc_hoi_muc_an_toan_sau_day']); source_kind='dong_tien_du_bao'; note='Ngày phục hồi dòng tiền, chưa xác nhận khoản thu cụ thể.'
        else: note='Chưa phục hồi mức an toàn trong 26 tuần.'
    if c.get('whatif_ngay_tra_no'):
        repayment=day(c['whatif_ngay_tra_no']); source_kind='gia_dinh_ngay_tra_no'; ref='whatif_ngay_tra_no'
    elif c.get('whatif_ky_han_vay_ngay') not in (None,''):
        repayment=disb+timedelta(days=int(c['whatif_ky_han_vay_ngay'])); source_kind='gia_dinh_ky_han'; ref='whatif_ky_han'
    days=max(7,((repayment or horizon)-disb).days); maxdays=n(p,'ky_han_toi_da_ngay'); rate=dec(c,'lai_suat_han_muc_hien_huu') if src=='han_muc_hien_huu' else (dec(p,'lai_suat_nam_toi_thieu')+(dec(p,'lai_suat_nam_toi_da')-dec(p,'lai_suat_nam_toi_thieu'))*min(Decimal(1),{1:Decimal('.15'),2:Decimal('.55'),3:Decimal('.85')}.get(n(c,'nhom_no_cic'),Decimal(1))+(Decimal('.1') if n(c,'so_nam_hoat_dong')<3 else Decimal(0)))).quantize(Decimal('.0001'),rounding=ROUND_HALF_UP)
    rate=max(Decimal(0),rate+Decimal(str(c.get('whatif_lai_suat_delta_pt') or 0))/100)  # what-if: lãi suất đổi x điểm phần trăm
    fee_rate=max(Decimal(0),dec(p,'phi_khoan_vay_pct')+Decimal(str(c.get('whatif_phi_delta_pt') or 0))/100)
    cost=int((Decimal(amount)*(rate*days/365+fee_rate)).quantize(Decimal('1'),rounding=ROUND_HALF_UP)); interest_vnd=int((Decimal(amount)*rate*days/365).quantize(Decimal('1'),rounding=ROUND_HALF_UP)); fee_vnd=cost-interest_vnd; coverage=amount/need if need else 0
    left=(critical-now).days
    if s['tuan_am_dau_tien']==1: left=min(left,4)
    urgent=left<=4 and not n(c,'so_ngay_co_the_tu_xoay'); timely=lead<=left+n(c,'so_ngay_co_the_tu_xoay'); cost_score=max(0,min(1,(.1-cost/amount)/.1)) if amount else 0; tenor_score=min(1,maxdays/days)
    alloc=compute_weights(urgent,delta_risk); weights=alloc['weights_tuple']
    raw_parts=(coverage,cost_score,1 if timely else .15,tenor_score)
    points=[round(100*a*b,4) for a,b in zip(weights,raw_parts)]
    penalty=25 if exceeds_multiple(days,maxdays,5,4) else 0
    score=100*sum(a*b for a,b in zip(weights,raw_parts))-penalty
    rejected=[]
    if not need: rejected.append('khong_can_von')
    if amount<50_000_000: rejected.append('duoi_50_trieu')
    if exceeds_multiple(days,maxdays,3,2): rejected.append('vuot_1_5_ky_han')
    if not repayment or repayment<disb: rejected.append('chua_xac_dinh_ngay_tra_no')
    return dict(case_id=c['case_id'],ma_san_pham=pid,ten_san_pham=p['ten_san_pham'],nha_cung_cap=p['nha_cung_cap'],nhom=p['nhom'],nguon_tai_san=src,yeu_cau_tsbd=p['yeu_cau_tsbd'],so_ngay_giai_ngan=lead,ty_le_ung_truoc=p['ty_le_ung_truoc'],tran_ap_dung_vnd=cap,gia_tri_nguon_vnd=val if val is not None else '',nhu_cau_vnd=need,so_tien_tai_tro_vnd=amount,han_muc_toi_da_kha_dung_vnd=max_eligible_amount,ty_le_dap_ung=round(coverage,6),lai_suat_nam=str(rate),phi_pct=str(fee_rate),co_so_lai_suat=p['co_so_lai_suat'],lai_suat_thang_cong_khai=p.get('lai_suat_thang_cong_khai',''),tien_lai_vnd=interest_vnd,phi_khoan_vay_vnd=fee_vnd,chi_phi_uoc_tinh_vnd=cost,so_ngay_su_dung_von=days,ky_han_toi_da_ngay=maxdays,ngay_giai_ngan_gia_dinh=str(disb),ngay_chi_dung_de_tinh=str(critical),kip_tien_do=int(timely),nguon_tra_no_tham_chieu=ref,loai_nguon_tra_no=source_kind,ngay_tra_no_tham_chieu=str(repayment or ''),ghi_chu=note,diem_thanh_phan=points,phat_ky_han=penalty,diem=round(max(0,score),4),delta_risk=alloc['delta_risk'],delta_risk_effective=alloc['delta_risk_effective'],dat_danh_gia_so_bo=int(not rejected),ly_do_loai_danh_gia='|'.join(rejected),can_rm_xac_minh=1)

def evaluate_sme_baseline(sme_id, db_path=DEFAULT_DB_PATH, delta_risk=0):
    """Fetch 1 SME by sme_id from SQLite and compute baseline evaluation for all Appendix-A-eligible products."""
    inp=get_sme_bundle(sme_id,db_path=db_path)['engine_inputs']
    c=inp['case']; s,w=forecast(c,inp['weekly'])
    if not s['nhu_cau_von_btc_vnd']:
        return []
    results=[evaluate(c,p,s,w,inp['accounts_receivable'],inp['sales_orders'],delta_risk=delta_risk) for p in inp['products'] if not eligibility(c,p)]
    results.sort(key=lambda x:(-x['diem'],x['chi_phi_uoc_tinh_vnd'],x['ngay_giai_ngan_gia_dinh'],x['ma_san_pham']))
    return results

if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description='Chấm điểm cơ sở các sản phẩm tài trợ cho 1 doanh nghiệp qua sme_id từ Database.')
    parser.add_argument('sme_id',help='Mã doanh nghiệp (sme_id) trong kho lưu trữ SQLite.')
    parser.add_argument('--product',help='Mã sản phẩm cụ thể (nếu bỏ trống sẽ chấm tất cả sản phẩm đạt Phụ lục A).')
    parser.add_argument('--db',default=str(DEFAULT_DB_PATH),help='Đường dẫn file SQLite DB.')
    parser.add_argument('--delta-risk',type=int,default=0,help='Độ dịch chuyển khẩu vị rủi ro Δ ∈ [-12, +12].')
    args=parser.parse_args()
    out=evaluate(args.sme_id,args.product,db_path=args.db,delta_risk=args.delta_risk) if args.product else evaluate_sme_baseline(args.sme_id,db_path=args.db,delta_risk=args.delta_risk)
    print(json.dumps(out,ensure_ascii=False,indent=2))
