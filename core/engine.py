"""Deterministic cashflow and Appendix A rule engine backed by SQLite storage via sme_id; no AI or credit approval."""
import argparse, csv, json, math, sys
from collections import defaultdict, Counter
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path
from storage.db import DEFAULT_DB_PATH, ensure_ready_db, load_all_products, load_product, load_sme_bundle

ROOT=Path(__file__).resolve().parent.parent
D=ROOT/'data'; O=ROOT/'outputs'; P=ROOT/'practice_set'

def read(path):
    with open(path,encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
def write(path,rows):
    if not rows: raise ValueError(f'Empty output: {path}')
    with open(path,'w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
def n(r,k): return int(r[k])
def dec(r,k): return Decimal(r[k])
def round1000(x): return int((Decimal(x)/1000).quantize(Decimal('1'),rounding=ROUND_HALF_EVEN)*1000)
def ceil_m(x): return ((max(0,x)+999999)//1000000)*1000000
def day(s): return date.fromisoformat(s)
def groups(rows,key='sme_id'):
    d=defaultdict(list)
    for r in rows: d[r[key]].append(r)
    return d

def get_sme_bundle(sme_id, db_path=DEFAULT_DB_PATH, auto_seed=True):
    """Fetch all evaluation tables and engine-ready records of one business by sme_id from SQLite."""
    ready=ensure_ready_db(db_path=db_path, data_dir=D, auto_seed=auto_seed)
    return load_sme_bundle(sme_id=sme_id, db_path=ready)

def get_product(ma_san_pham, db_path=DEFAULT_DB_PATH, auto_seed=True):
    """Fetch a single financing product by ma_san_pham from SQLite."""
    ready=ensure_ready_db(db_path=db_path, data_dir=D, auto_seed=auto_seed)
    return load_product(ma_san_pham=ma_san_pham, db_path=ready)

def get_all_products(db_path=DEFAULT_DB_PATH, auto_seed=True):
    """Fetch all financing products from SQLite."""
    ready=ensure_ready_db(db_path=db_path, data_dir=D, auto_seed=auto_seed)
    return load_all_products(db_path=ready)

HARD={'bat_dong_san','may_moc','so_tiet_kiem'}
AGRI={'dat_nong_nghiep','kho_nong_san'}

def in_scope(c,p):
    if c['pham_vi_tu_van']=='thi_truong': return p['pham_vi']=='thi_truong'
    if c['pham_vi_tu_van']=='chi_vpbank': return p['nha_cung_cap']=='VPBank'
    raise ValueError('Unknown advisory scope')

def source_value(c,p):
    s=p['nguon_tai_san']; a=c['loai_tsbd']; v=n(c,'gia_tri_tsbd_vnd')
    mapping={'han_muc_hien_huu':'han_muc_chua_dung_vnd','khoan_phai_thu':'cong_no_xac_nhan_vnd','don_hang':'chi_phi_don_hang_vnd','chuoi_cung_ung':'cong_no_xac_nhan_vnd','chung_tu_xuat':'chung_tu_xuat_vnd','san_tmdt':'doanh_thu_san_cho_ve_vnd'}
    if s in mapping:
        if s=='chung_tu_xuat' and not n(c,'co_bo_chung_tu_xuat'): return 0
        return n(c,mapping[s])
    if s=='tsbd_cung': return v if a in HARD else 0
    if s=='hang_ton_hoac_tsbd': return v if a in HARD|{'hang_ton'} else 0
    if s=='nong_san': return v if a in AGRI else 0
    if s in {'tin_chap','tin_chap_co_dieu_kien'}: return None
    raise ValueError(f'Unknown funding source: {s}')

def validate_case(c):
    if not c.get('sme_id') or c.get('case_id')!=c['sme_id']: raise ValueError('Invalid case identity')
    if c['loai_hinh'] not in {'TNHH MTV','TNHH','DNTN','CP','Hộ kinh doanh'}: raise ValueError('Unknown business type')
    if c['pham_vi_tu_van'] not in {'thi_truong','chi_vpbank'}: raise ValueError('Unknown advisory scope')
    if n(c,'nhom_no_cic') not in range(1,6): raise ValueError('Invalid CIC')
    for k in ('no_qua_han','co_hoa_don_dien_tu','co_chuong_trinh_chuoi','co_bo_chung_tu_xuat'):
        if n(c,k) not in (0,1): raise ValueError(f'Invalid boolean: {k}')
    for k in ('so_thang_hoat_dong','so_nam_hoat_dong','doanh_thu_12_thang_vnd','chi_phi_van_hanh_thang_vnd','gia_tri_tsbd_vnd','han_muc_chua_dung_vnd','cong_no_xac_nhan_vnd','chi_phi_don_hang_vnd','chung_tu_xuat_vnd','doanh_thu_san_cho_ve_vnd','so_ngay_co_the_tu_xoay'):
        if n(c,k)<0: raise ValueError(f'Negative field: {k}')
    if c['loai_tsbd'] not in HARD|AGRI|{'khong','hang_ton'}: raise ValueError('Unknown collateral type')
    # A zero-valued asset is not proof of usable collateral; contradictory records require review.
    if (c['loai_tsbd']=='khong') != (n(c,'gia_tri_tsbd_vnd')==0): raise ValueError('Inconsistent collateral type/value')
    for k in ('loi_nhuan_gop_pct','chi_phi_van_hanh_tren_doanh_thu','lai_suat_han_muc_hien_huu'):
        v=dec(c,k)
        if not v.is_finite() or (k!='loi_nhuan_gop_pct' and v<0): raise ValueError(f'Invalid ratio: {k}')
    day(c['ngay_danh_gia']); n(c,'tien_kha_dung_vnd')
    if c['ngay_chi_trong_yeu']: day(c['ngay_chi_trong_yeu'])

def validate_product(p):
    if n(p,'cic_toi_da') not in range(1,6) or n(p,'ky_han_toi_da_ngay')<=0: raise ValueError('Invalid product CIC/tenor')
    if p['doi_tuong'] not in {'all','doanh_nghiep','ho_kinh_doanh'} or p['pham_vi'] not in {'thi_truong','tu_van_vpbank'}: raise ValueError('Invalid product scope/segment')
    for k in ('so_ngay_giai_ngan','han_muc_toi_da_vnd','so_thang_hoat_dong_toi_thieu','so_nam_hoat_dong_toi_thieu','doanh_thu_toi_thieu_vnd'):
        if n(p,k)<0: raise ValueError(f'Invalid product: {k}')
    for k in ('lai_suat_nam_toi_thieu','lai_suat_nam_toi_da','phi_khoan_vay_pct','ty_le_ung_truoc'):
        v=dec(p,k)
        if not v.is_finite() or not 0<=v<=1: raise ValueError(f'Invalid product ratio: {k}')
    if dec(p,'lai_suat_nam_toi_thieu')>dec(p,'lai_suat_nam_toi_da'): raise ValueError('Invalid rate range')

def eligibility(c,p,db_path=DEFAULT_DB_PATH):
    """Return every binding violation, ordered by Appendix A.
    c may be a case dict or sme_id string (fetched from SQLite); p may be a product dict or ma_san_pham string.
    """
    if isinstance(c,str): c=get_sme_bundle(c,db_path=db_path)['engine_inputs']['case']
    if isinstance(p,str): p=get_product(p,db_path=db_path)
    validate_case(c); validate_product(p)
    fail=[]
    def add(rule,msg): fail.append((rule,msg))
    id=p['ma_san_pham']; hkd=c['loai_hinh']=='Hộ kinh doanh'; a=c['loai_tsbd']; source=p['nguon_tai_san']
    if not in_scope(c,p): add('R01','Ngoài phạm vi tư vấn')
    if hkd and p['doi_tuong']=='doanh_nghiep': add('R01','Sản phẩm chỉ dành cho doanh nghiệp')
    if not hkd and p['doi_tuong']=='ho_kinh_doanh': add('R01','Sản phẩm chỉ dành cho hộ kinh doanh')
    if n(c,'no_qua_han'): add('R02','Đang có nợ quá hạn - kênh không nhận hồ sơ mới')
    if n(c,'nhom_no_cic')>n(p,'cic_toi_da'): add('R02',f"Nhóm nợ CIC {c['nhom_no_cic']} vượt trần {p['cic_toi_da']}")
    if n(c,'so_thang_hoat_dong')<n(p,'so_thang_hoat_dong_toi_thieu'): add('R03','Chưa đủ số tháng hoạt động')
    elif n(c,'so_nam_hoat_dong')<n(p,'so_nam_hoat_dong_toi_thieu'): add('R03','Chưa đủ số năm hoạt động')
    if n(c,'doanh_thu_12_thang_vnd')<n(p,'doanh_thu_toi_thieu_vnd'): add('R04','Doanh thu 12 tháng dưới mức tối thiểu')
    if p['nganh_ap_dung']!='all' and c['ma_nganh'] not in p['nganh_ap_dung'].split('|'): add('R05','Sản phẩm không áp dụng cho ngành này')
    if id=='P-VPB-OD-HDDT' and not n(c,'co_hoa_don_dien_tu'): add('R06','Chưa dùng hóa đơn điện tử')
    if id=='P-VPB-LIMIT' and c['ngan_hang_chinh']!='VPBank': add('R06','Ngân hàng chính không phải VPBank')
    if n(p,'yeu_cau_chuong_trinh_scf') and not n(c,'co_chuong_trinh_chuoi'): add('R07','Người mua chưa mở chương trình tài trợ chuỗi')
    if p['yeu_cau_tsbd']=='cung' and a not in HARD: add('R08','Thiếu tài sản bảo đảm cứng')
    if p['yeu_cau_tsbd']=='hang_ton' and a not in HARD|{'hang_ton'}: add('R08','Không có hàng tồn hoặc tài sản mà sản phẩm nhận')
    if p['yeu_cau_tsbd']=='dat_nong_nghiep' and a not in AGRI: add('R08','Thiếu tài sản nông nghiệp')
    v=source_value(c,p)
    if v is not None and v<=0: add('R09','Không có nguồn tài trợ phù hợp với sản phẩm')
    if n(c,'doanh_thu_san_cho_ve_vnd')>0 and source in {'tin_chap','tin_chap_co_dieu_kien'}: add('R09','Doanh thu sàn đang bị giữ nên dùng kênh ứng doanh thu sàn, không dùng tín chấp chung')
    if id=='P-VPB-REV' and not (a in HARD|{'hang_ton'} or (n(c,'nhom_no_cic')==1 and n(c,'doanh_thu_12_thang_vnd')>=20_000_000_000)): add('R10','Chưa đủ điều kiện tín chấp hoặc chưa có tài sản cho vay tuần hoàn')
    return fail

def forecast(c,rows=None,db_path=DEFAULT_DB_PATH):
    """Compute 26-week cashflow balances and borrowing need for 1 SME.
    c may be a case dict or sme_id string; if rows is None, weekly cashflows are loaded from SQLite by sme_id.
    """
    if isinstance(c,str):
        inp=get_sme_bundle(c,db_path=db_path)['engine_inputs']
        c=inp['case']
        if rows is None: rows=inp['weekly']
    elif rows is None:
        rows=get_sme_bundle(c['sme_id'],db_path=db_path)['engine_inputs']['weekly']
    validate_case(c)
    if any(r.get('sme_id')!=c['sme_id'] for r in rows): raise ValueError('Cashflow customer ID mismatch')
    if any(n(r,k)<0 for r in rows for k in ('thu_ky_vong_vnd','chi_ky_vong_vnd')): raise ValueError('Negative inflow/outflow')
    rows=sorted(rows,key=lambda r:n(r,'tuan')); sid=c['sme_id']; opening=n(c,'tien_kha_dung_vnd'); b=opening; out=[]
    if [n(r,'tuan') for r in rows]!=list(range(1,27)): raise ValueError(f'{sid}: missing/duplicate weeks')
    buf=round1000(max(Decimal(n(c,'chi_phi_van_hanh_thang_vnd'))*14/30,Decimal(30_000_000)))
    brd=round1000(Decimal(n(c,'chi_phi_van_hanh_thang_vnd'))/4)
    for r in rows:
        k=n(r,'tuan'); start=day(c['ngay_danh_gia'])+timedelta(days=7*(k-1)); end=start+timedelta(days=6)
        if r['ngay_bat_dau']!=str(start) or r['ngay_ket_thuc']!=str(end): raise ValueError(f'{sid}: bad dates')
        x=b+n(r,'thu_ky_vong_vnd')-n(r,'chi_ky_vong_vnd')
        out.append(dict(case_id=c['case_id'],sme_id=sid,tuan=k,cua_so=r['cua_so'],ngay_bat_dau=str(start),ngay_ket_thuc=str(end),so_du_dau_vnd=b,thu_ky_vong_vnd=n(r,'thu_ky_vong_vnd'),chi_ky_vong_vnd=n(r,'chi_ky_vong_vnd'),so_du_cuoi_vnd=x,thieu_tien_thuc_te_vnd=max(0,-x),thieu_muc_an_toan_btc_vnd=max(0,buf-x),thieu_muc_an_toan_brd25_vnd=max(0,brd-x)))
        b=x
    balances=[r['so_du_cuoi_vnd'] for r in out]; mn=min(balances); trough=balances.index(mn)+1; neg=[i+1 for i,x in enumerate(balances) if x<0]; low=[i+1 for i,x in enumerate(balances) if x<buf]; need=ceil_m(buf-mn); brneed=max(0,brd-mn)
    def episodes(indices):
        e=[]
        for k in indices:
            if e and e[-1][-1]+1==k: e[-1].append(k)
            else: e.append([k])
        return '|'.join(f'{v[0]}-{v[-1]}' for v in e)
    recovery=next((k for k in range(trough+1,27) if balances[k-1]>=buf),None) if low else None
    structural=dec(c,'loi_nhuan_gop_pct')<dec(c,'chi_phi_van_hanh_tren_doanh_thu')-Decimal('.005') and need>n(c,'chi_phi_van_hanh_thang_vnd')
    summary=dict(case_id=c['case_id'],sme_id=sid,ten_doanh_nghiep=c['ten_doanh_nghiep'],loai_hinh=c['loai_hinh'],ma_nganh=c['ma_nganh'],pham_vi_tu_van=c['pham_vi_tu_van'],tien_kha_dung_dau_ky_vnd=opening,so_du_thap_nhat_vnd=mn,tuan_so_du_thap_nhat=trough,tuan_am_dau_tien=neg[0] if neg else '',tuan_thung_muc_an_toan_dau_tien=low[0] if low else '',so_du_thap_nhat_13t_vnd=min(balances[:13]),so_tuan_am=len(neg),tham_hut_thuc_te_vnd=max(0,-mn),muc_an_toan_btc_vnd=buf,nhu_cau_von_btc_vnd=need,muc_an_toan_brd25_vnd=brd,nhu_cau_von_brd25_vnd=brneed,han_muc_chua_dung_vnd=n(c,'han_muc_chua_dung_vnd'),nhu_cau_vay_moi_brd25_vnd=max(0,brneed-n(c,'han_muc_chua_dung_vnd')),trang_thai_von='can_bo_sung_von' if need else 'khong_can_von',nhu_cau_von_btc_13t_vnd=ceil_m(buf-min(balances[:13])),so_du_cuoi_tuan_26_vnd=b,ngay_bat_dau_tuan_am=out[neg[0]-1]['ngay_bat_dau'] if neg else '',cac_dot_am=episodes(neg),so_ngay_am_quy_doi_tuan=len(neg)*7,cac_dot_duoi_muc_an_toan=episodes(low),tuan_phuc_hoi_muc_an_toan_sau_day=recovery or '',ngay_phuc_hoi_muc_an_toan=out[recovery-1]['ngay_ket_thuc'] if recovery else '',chua_phuc_hoi_muc_an_toan_cuoi_ky=int(b<buf),thieu_hut_co_cau=int(structural),loi_nhuan_gop_pct=c['loi_nhuan_gop_pct'],chi_phi_van_hanh_tren_doanh_thu=c['chi_phi_van_hanh_tren_doanh_thu'],ngay_chi_trong_yeu=c['ngay_chi_trong_yeu'])
    return summary,out

def run_engine_for_sme(sme_id, db_path=DEFAULT_DB_PATH, auto_seed=True):
    """Fetch 1 SME by sme_id from SQLite and compute 26-week forecast + Appendix A eligibility across all products."""
    bundle=get_sme_bundle(sme_id,db_path=db_path,auto_seed=auto_seed)
    inp=bundle['engine_inputs']; c=inp['case']; products=inp['products']
    summary,detail=forecast(c,inp['weekly'])
    eligibility_rows=[]
    for p in products:
        fails=eligibility(c,p); rules={r for r,_ in fails}
        eligibility_rows.append(dict(
            case_id=c['case_id'],
            ma_san_pham=p['ma_san_pham'],
            ten_san_pham=p['ten_san_pham'],
            nha_cung_cap=p['nha_cung_cap'],
            pham_vi_tu_van=c['pham_vi_tu_van'],
            trong_pham_vi=int(in_scope(c,p)),
            phu_hop=int(not fails),
            rule_dau_tien=fails[0][0] if fails else '',
            ly_do=fails[0][1] if fails else 'Đạt điều kiện hồ sơ',
            tat_ca_rule='|'.join(sorted(rules)),
            tat_ca_ly_do=' | '.join(msg for _,msg in fails),
            **{f'R{i:02d}_pass':int(f'R{i:02d}' not in rules) for i in range(1,11)}
        ))
    return dict(sme_id=bundle['sme_id'],case_id=bundle['case_id'],bundle=bundle,summary=summary,weekly_26=detail,eligibility=eligibility_rows)

def main(sme_id, db_path=DEFAULT_DB_PATH):
    return run_engine_for_sme(sme_id=sme_id, db_path=db_path)

if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description='Tính dự báo dòng tiền 26 tuần và lọc điều kiện Phụ lục A cho 1 doanh nghiệp qua sme_id trong Database.')
    parser.add_argument('sme_id',help='Mã doanh nghiệp (sme_id) trong kho lưu trữ SQLite.')
    parser.add_argument('--db',default=str(DEFAULT_DB_PATH),help='Đường dẫn file SQLite DB.')
    parser.add_argument('--summary-only',action='store_true',help='Lược bỏ mảng chi tiết 26 tuần.')
    parser.add_argument('--out',help='Đường dẫn file JSON ghi kết quả.')
    args=parser.parse_args()
    res=run_engine_for_sme(args.sme_id,db_path=args.db)
    payload={
        'sme_id':res['sme_id'],
        'case_id':res['case_id'],
        'summary':res['summary'],
        **({'weekly_26':res['weekly_26']} if not args.summary_only else {}),
        'eligibility_in_scope':[e for e in res['eligibility'] if e['trong_pham_vi']],
    }
    txt=json.dumps(payload,ensure_ascii=False,indent=2)
    if args.out:
        out_p=Path(args.out); out_p.parent.mkdir(parents=True,exist_ok=True); out_p.write_text(txt+'\n',encoding='utf-8')
    print(txt)
