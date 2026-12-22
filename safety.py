"""Conservative, explicitly hypothetical financing safety gates backed by SQLite via sme_id. No transactions or approval."""
import argparse, json, sys
from engine import *
from decimal import ROUND_HALF_UP
from baseline_evaluate import evaluate as baseline
from money import exceeds_multiple
from stress import StressInput, run_matrix

DOCS={
 'han_muc_hien_huu':'Xác nhận hạn mức khả dụng|Điều khoản và lịch trả nợ',
 'tsbd_cung':'Hồ sơ sở hữu tài sản|Định giá và kiểm tra thế chấp',
 'hang_ton_hoac_tsbd':'Chứng từ hàng tồn/tài sản|Định giá và kiểm tra thế chấp',
 'khoan_phai_thu':'Hóa đơn|Xác nhận công nợ|Quyền chuyển nhượng khoản phải thu',
 'chuoi_cung_ung':'Xác nhận chương trình chuỗi|Hóa đơn và xác nhận người mua',
 'chung_tu_xuat':'Bộ chứng từ xuất khẩu|Xác nhận thanh toán',
 'san_tmdt':'Sao kê sàn|Xác nhận doanh thu chờ về',
 'don_hang':'Hợp đồng/đơn hàng|Dự toán chi phí|Lịch giao và thu tiền',
 'nong_san':'Hồ sơ tài sản nông nghiệp|Kế hoạch mùa vụ và đầu ra',
 'tin_chap':'Phương án sử dụng vốn|Chứng minh dòng tiền trả nợ',
 'tin_chap_co_dieu_kien':'Phương án sử dụng vốn|Chứng minh dòng tiền trả nợ|Hồ sơ tài sản nếu áp dụng',
}
def money(x): return int(Decimal(x).quantize(Decimal('1'),rounding=ROUND_HALF_UP))

def customer_avg_delays(ar):
    """Average historical payment delay (days) per customer_id from paid ('da_thu') invoices."""
    by_cust=defaultdict(list)
    for r in ar:
        if r.get('trang_thai')!='da_thu': continue
        cid=r.get('customer_id'); due=r.get('han_thanh_toan'); paid=r.get('ngay_thu_du_kien')
        if not cid or not due or not paid: continue
        by_cust[cid].append(max(0,(day(paid)-day(due)).days))
    return {cid:money(Decimal(sum(vals))/Decimal(len(vals))) for cid,vals in by_cust.items() if vals}

def simulate(w,disb,repay,amount,cost,shock=False,receipts=(),delay_days=0,inflow_mult=None,outflow_mult=None):
    """Week-end balances; fee+interest at maturity, bullet principal. No receipt added to baseline.
    Delay stress moves only receipts that can be mapped to available weekly inflow.
    delay_days may be an int or a mapping {receipt_id: delay_days}.
    inflow_mult/outflow_mult (Decimal) nhân thu/chi mỗi tuần; shock=True tương đương (0,95; 1,05).
    """
    if shock and inflow_mult is None and outflow_mult is None: inflow_mult,outflow_mult=Decimal('.95'),Decimal('1.05')
    if not w or len(w)!=26 or [n(x,'tuan') for x in w]!=list(range(1,27)): raise ValueError('Invalid simulation weeks')
    if amount<0 or cost<0 or repay<disb: raise ValueError('Invalid financing schedule')
    start=day(w[0]['ngay_bat_dau']); end=day(w[-1]['ngay_ket_thuc'])
    if not start<=disb<=repay<=end: raise ValueError('Schedule outside forecast horizon')
    b=n(w[0],'so_du_dau_vnd'); out=[]; shifts=Counter()
    if delay_days:
        for rid,d,v in receipts:
            dd=delay_days.get(rid,0) if isinstance(delay_days,dict) else delay_days
            if not dd: continue
            k=(d-start).days//7; j=(d+timedelta(days=dd)-start).days//7
            if not 0<=k<26: raise ValueError('Receipt outside horizon')
            shifts[k]-=v; shifts[j]+=v
        if any(n(r,'thu_ky_vong_vnd')+shifts[i]<0 for i,r in enumerate(w)): raise ValueError('Receipt cannot be mapped to forecast')
    for i,r in enumerate(w):
        a=day(r['ngay_bat_dau']); z=day(r['ngay_ket_thuc']); inflow=n(r,'thu_ky_vong_vnd')+shifts[i]; outflow=n(r,'chi_ky_vong_vnd')
        if inflow_mult is not None: inflow=money(Decimal(inflow)*Decimal(inflow_mult))
        if outflow_mult is not None: outflow=money(Decimal(outflow)*Decimal(outflow_mult))
        draw=amount if a<=disb<=z else 0; principal=amount if a<=repay<=z else 0; fee=cost if principal else 0
        b+=inflow-outflow+draw-principal-fee
        out.append(dict(tuan=i+1,inflow_vnd=inflow,outflow_vnd=outflow,disbursement_vnd=draw,principal_vnd=principal,interest_and_fee_vnd=fee,balance_vnd=b))
    return out

def source_pool(c,p,ar,orders,disb,repay,ref,w):
    """Actual source identifiers, amounts, expected dates; no claim of legal assignment."""
    src=p['nguon_tai_san']; restricted=src in {'khoan_phai_thu','chuoi_cung_ung','chung_tu_xuat','san_tmdt','don_hang','nong_san'}
    pool=[]
    for r in ar:
        if r['sme_id']!=c['sme_id']: raise ValueError('Foreign AR')
        if not r['ngay_thu_du_kien'] or n(r,'con_lai_vnd')<=0: continue
        if restricted and r['invoice_id']!=ref: continue
        if restricted and src in {'khoan_phai_thu','chuoi_cung_ung'} and (not n(r,'xac_nhan_cong_no') or r['phan_loai_khach']=='san_tmdt'): continue
        d=day(r['ngay_thu_du_kien'])
        if disb<=d<=repay: pool.append((r['invoice_id'],d,n(r,'con_lai_vnd')))
    for r in orders:
        if r['sme_id']!=c['sme_id']: raise ValueError('Foreign order')
        if not r['ngay_thu_tien_du_kien'] or r['trang_thai']!='da_ky_chua_giao': continue
        if restricted and r['order_id']!=ref: continue
        d=day(r['ngay_thu_tien_du_kien']); v=max(0,n(r,'gia_tri_hop_dong_vnd')-n(r,'da_tam_ung_vnd'))
        if disb<=d<=repay and v: pool.append((r['order_id'],d,v))
    # Harvest proxy: incremental weekly inflow above adjacent ordinary weeks.
    if src=='nong_san':
        if not c['ngay_thu_vu_du_kien']: return []
        d=day(c['ngay_thu_vu_du_kien'])
        if not disb<=d<=repay: return []
        k=(d-day(w[0]['ngay_bat_dau'])).days//7
        if not 0<k<len(w)-1: return []
        ordinary=max(n(w[k-1],'thu_ky_vong_vnd'),n(w[k+1],'thu_ky_vong_vnd'))
        # Subtract known receipts as well (conservative; may overlap ordinary inflow).
        a=day(w[k]['ngay_bat_dau']); z=day(w[k]['ngay_ket_thuc'])
        known=sum(n(r,'con_lai_vnd') for r in ar if r['ngay_thu_du_kien'] and a<=day(r['ngay_thu_du_kien'])<=z and n(r,'con_lai_vnd')>0)
        known+=sum(max(0,n(r,'gia_tri_hop_dong_vnd')-n(r,'da_tam_ung_vnd')) for r in orders if r['trang_thai']=='da_ky_chua_giao' and r['ngay_thu_tien_du_kien'] and a<=day(r['ngay_thu_tien_du_kien'])<=z)
        proxy=max(0,n(w[k],'thu_ky_vong_vnd')-ordinary-known)
        return [('vu_mua_du_bao:'+c['sme_id'],d,proxy)] if proxy else []
    # Avoid assigning more named receipts than aggregate forecast inflows for their week.
    # Prefer latest receipts; entire invoice must fit. This is a plausibility check, not reconciliation.
    start=day(w[0]['ngay_bat_dau']); capacity={i:n(r,'thu_ky_vong_vnd') for i,r in enumerate(w)}; selected=[]; seen=set()
    for id,d,v in sorted(pool,key=lambda x:(x[1],x[2],x[0]),reverse=True):
        k=(d-start).days//7
        if id not in seen and k in capacity and v<=capacity[k]:
            selected.append((id,d,v)); capacity[k]-=v; seen.add(id)
    return selected

def evaluate_safe(c,p,s=None,w=None,ar=None,orders=None,docs=None,db_path=DEFAULT_DB_PATH,delta_risk=0):
    """Run guarded safety gates and 26-week base/stress simulations for 1 SME (dict or sme_id) and 1 product."""
    if isinstance(c,str) or any(x is None for x in (s,w,ar,orders,docs)):
        sid=c if isinstance(c,str) else c['sme_id']
        inp=get_sme_bundle(sid,db_path=db_path)['engine_inputs']
        if isinstance(c,str): c=inp['case']
        if ar is None: ar=inp['accounts_receivable']
        if orders is None: orders=inp['sales_orders']
        if docs is None: docs=inp['credit_file_items']
        if s is None or w is None: s,w=forecast(c,inp['weekly'])
    if isinstance(p,str): p=get_product(p,db_path=db_path)

    if any(x.get('sme_id')!=c['sme_id'] for x in [*w,*ar,*orders,*docs]) or s['case_id']!=c['case_id']: raise ValueError('Cross-customer evaluation input')
    if eligibility(c,p): raise ValueError('Product not eligible under Appendix A')
    e=baseline(c,p,s,w,ar,orders,delta_risk=delta_risk); amount=e['so_tien_tai_tro_vnd']; cost=e['chi_phi_uoc_tinh_vnd']; buf=s['muc_an_toan_btc_vnd']; disb=day(e['ngay_giai_ngan_gia_dinh']); rep=e['ngay_tra_no_tham_chieu']; flags=[]; sim=[]; stress=[]; delay=[]; receipts=[]; total=amount+cost
    if not e['dat_danh_gia_so_bo']: flags.append('BASELINE_REJECTED')
    if not e['kip_tien_do'] or disb>day(e['ngay_chi_dung_de_tinh']): flags.append('LATE_DISBURSEMENT_OR_BRIDGE_UNVERIFIED')
    if exceeds_multiple(e['so_ngay_su_dung_von'],e['ky_han_toi_da_ngay'],3,2): flags.append('TENOR_EXCEEDED')
    if c.get('whatif_so_tien_vay_vnd') not in (None,'') and amount>int(e.get('han_muc_toi_da_kha_dung_vnd') or amount): flags.append('EXCEEDS_PRODUCT_LIMIT')
    if amount<s['nhu_cau_von_btc_vnd']: flags.append('FUNDING_GAP_UNVERIFIED')
    if s['thieu_hut_co_cau']: flags.append('STRUCTURAL_DEFICIT')
    receipt_delays={}
    stress_matrix=None
    delay_status='INSUFFICIENT_DATA'
    delay_note='Không đủ dữ liệu nguồn thu hoặc lịch sử trả chậm của khách hàng để mô phỏng thu chậm.'
    if rep:
        repay=day(rep)
        # Align actual repayment date to minimum 7-day use; never simulate beyond horizon.
        repay=max(repay,disb+timedelta(days=7)); e['ngay_tra_no_tham_chieu']=str(repay)
        if day(w[0]['ngay_bat_dau'])<=disb<=repay<=day(w[-1]['ngay_ket_thuc']):
            receipts=source_pool(c,p,ar,orders,disb,repay,e['nguon_tra_no_tham_chieu'],w)
            if sum(v for _,_,v in receipts)<total: flags.append('NAMED_SOURCE_INSUFFICIENT')
            sim=simulate(w,disb,repay,amount,cost)
            stress=simulate(w,disb,repay,amount,cost,shock=True)
            fixed_delay=int(c.get('whatif_tra_cham_ngay') or 0)  # what-if: mọi khoản thu trả nợ về trễ đúng số ngày này
            if receipts and fixed_delay:
                receipt_delays={rid:fixed_delay for rid,_,_ in receipts}
                delay=simulate(w,disb,repay,amount,cost,receipts=receipts,delay_days=receipt_delays)
                delay_status='SIMULATED'
                delay_note=''
            elif receipts:
                inv_cust={r['invoice_id']:r.get('customer_id','') for r in ar}
                avg_delays=customer_avg_delays(ar)
                missing_hist=[]
                for rid,_,_ in receipts:
                    cid=inv_cust.get(rid,'')
                    if cid and cid in avg_delays: receipt_delays[rid]=avg_delays[cid]
                    else: missing_hist.append(rid)
                if not missing_hist:
                    delay=simulate(w,disb,repay,amount,cost,receipts=receipts,delay_days=receipt_delays)
                    delay_status='SIMULATED'
                    delay_note=''
                else:
                    delay=[]
                    delay_status='INSUFFICIENT_DATA'
                    delay_note='Không đủ dữ liệu lịch sử trả chậm thực tế của khách hàng để mô phỏng thu chậm.'
            stress_matrix=run_matrix(StressInput(weekly=w,disbursement=disb,repayment=repay,amount=amount,base_cost=cost,annual_rate=e['lai_suat_nam'],fee_pct=e['phi_pct'],days_use=e['so_ngay_su_dung_von'],buffer=buf,receipts=receipts,historical_delays=receipt_delays if delay_status=='SIMULATED' else None))
            if min(x['balance_vnd'] for x in sim)<0: flags.append('POST_FINANCING_NEGATIVE')
            if min(x['balance_vnd'] for x in sim)<buf: flags.append('POST_FINANCING_BELOW_BUFFER')
        else: flags.append('SCHEDULE_OUTSIDE_HORIZON')
    else: flags.append('REPAYMENT_DATE_MISSING')
    if not receipts and 'NAMED_SOURCE_INSUFFICIENT' not in flags: flags.append('NAMED_SOURCE_MISSING')
    missing='|'.join(x['ten_ho_so'] for x in docs if x['trang_thai']=='thieu')
    status='BLOCKED_OR_UNVERIFIED' if flags else 'CONDITIONAL_RM_REVIEW'
    repayment_balance=next((x['balance_vnd'] for x in sim if x['principal_vnd']), '')
    delay_min=min((x['balance_vnd'] for x in delay),default='')
    delay_avg_str='|'.join(f'{rid}:{receipt_delays[rid]}d' for rid,_,_ in receipts if rid in receipt_delays) if delay_status=='SIMULATED' else ''
    ar_by_id={r['invoice_id']:r for r in ar}
    ord_by_id={r['order_id']:r for r in orders}
    sources_detail=[]
    for rid,d_dt,val_v in receipts:
        if rid in ar_by_id:
            s_kind='market' if ar_by_id[rid].get('phan_loai_khach')=='san_tmdt' else 'invoice'
        elif rid in ord_by_id:
            s_kind='order'
        else:
            s_kind='harvest'
        sources_detail.append({'id':rid,'day':str(d_dt),'amount':val_v,'kind':s_kind})
    start_w0=day(w[0]['ngay_bat_dau'])
    delayed_beyond=bool(
        delay_status=='SIMULATED'
        and any(((d_dt+timedelta(days=receipt_delays.get(rid,0)))-start_w0).days//7>=26 for rid,d_dt,_ in receipts)
    )
    order_net_benefit=None
    if p['nguon_tai_san']=='don_hang' and receipts:
        matched_ord=next((ord_by_id[rid] for rid,_,_ in receipts if rid in ord_by_id),None)
        if matched_ord:
            gross_ord=max(0,n(matched_ord,'gia_tri_hop_dong_vnd')-n(matched_ord,'chi_phi_thuc_hien_vnd'))
            order_net_benefit=gross_ord-cost
    tenor_note='Thời gian sử dụng vốn vượt kỳ hạn tối đa theo catalog (trong ngưỡng ≤ 1,5 lần); RM cần xác minh khả năng gia hạn hoặc quay vòng khoản vay.' if e['ky_han_toi_da_ngay']<e['so_ngay_su_dung_von'] and not exceeds_multiple(e['so_ngay_su_dung_von'],e['ky_han_toi_da_ngay'],3,2) else ''
    e.update(baseline_pass=e['dat_danh_gia_so_bo'],dat_danh_gia_so_bo=int(not flags),safety_status=status,safety_blockers='|'.join(flags),repayment_sources='|'.join(f'{id}@{d}:{v}' for id,d,v in receipts),repayment_sources_detail=sources_detail,repayment_source_total_vnd=sum(v for _,_,v in receipts),repayment_total_vnd=total,post_min_balance_vnd=min((x['balance_vnd'] for x in sim),default=''),post_negative_weeks=sum(x['balance_vnd']<0 for x in sim) if sim else '',post_below_buffer_weeks=sum(x['balance_vnd']<buf for x in sim) if sim else '',repayment_week_balance_vnd=repayment_balance,stress_5pct_min_vnd=min((x['balance_vnd'] for x in stress),default=''),stress_delay14_min_vnd=delay_min,stress_delay_min_vnd=delay_min,delay_avg_days=delay_avg_str,delay_simulation_status=delay_status,delay_simulation_note=delay_note,delayed_beyond=delayed_beyond,order_net_benefit_vnd=order_net_benefit,stress_risk=int(any(x['balance_vnd']<0 for x in stress+delay)),tenor_extension_note=tenor_note,common_docs_missing=missing,product_docs_to_verify=DOCS[p['nguon_tai_san']],document_status='CONDITIONAL_DOCUMENTS_REQUIRED',loan_approved=0)
    e['stress_matrix']=stress_matrix
    e['stress_max_risk_level']=stress_matrix['max_risk_level'] if stress_matrix else 'N/A'
    if e['stress_risk'] and not flags: e['safety_status']='CONDITIONAL_STRESS_MITIGATION_AND_RM_REVIEW'
    if p['nguon_tai_san']=='nong_san' and receipts:
        e['loai_nguon_tra_no']='vu_mua_uoc_tinh_tu_dong_tien'
        e['ghi_chu']='Nguồn vụ mùa là phần tăng dòng tiền tuần thu hoạch so với tuần liền kề, trừ khoản thu đã biết; chưa xác minh. RM phải xác nhận hợp đồng đầu ra, số tiền và ngày thu trước tư vấn.'
    if tenor_note:
        e['ghi_chu']=(e['ghi_chu']+' '+tenor_note).strip()
    if receipts: e['nguon_tra_no_tham_chieu']='|'.join(id for id,_,_ in receipts)
    else: e['nguon_tra_no_tham_chieu']=''
    return e,sim,stress,delay

if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description='Đánh giá cổng an toàn và mô phỏng dòng tiền sau vay cho 1 doanh nghiệp qua sme_id từ Database.')
    parser.add_argument('sme_id',help='Mã doanh nghiệp (sme_id) trong kho lưu trữ SQLite.')
    parser.add_argument('ma_san_pham',help='Mã sản phẩm cần kiểm tra an toàn (ví dụ: P-VPB-FACT).')
    parser.add_argument('--db',default=str(DEFAULT_DB_PATH),help='Đường dẫn file SQLite DB.')
    parser.add_argument('--include-simulations',action='store_true',help='Hiển thị chi tiết 26 tuần mô phỏng.')
    parser.add_argument('--delta-risk',type=int,default=0,help='Độ dịch chuyển khẩu vị rủi ro Δ ∈ [-12, +12].')
    args=parser.parse_args()
    row,base,stress,delay=evaluate_safe(args.sme_id,args.ma_san_pham,db_path=args.db,delta_risk=args.delta_risk)
    payload={'evaluation':row,**({'simulations':{'base':base,'inflow_minus5_outflow_plus5':stress,'named_receipts_customer_delay':delay}} if args.include_simulations else {})}
    print(json.dumps(payload,ensure_ascii=False,indent=2))
