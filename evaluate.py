"""V2: guarded financing evaluation and internal RM-only candidate output."""
from engine import *
from baseline_evaluate import GROUP
from safety import evaluate_safe

def run():
    cases,products,summaries,detail,elig,ct,et=main(); pd={p['ma_san_pham']:p for p in products}; ww=groups(detail); ar=groups(read(D/'accounts_receivable.csv')); orders=groups(read(D/'sales_orders.csv')); doc=groups(read(D/'credit_file_items.csv')); ee=groups(elig,'case_id'); ss={s['case_id']:s for s in summaries}; ev=[]; decisions=[]; simulations=[]
    for c in cases:
        sid=c['case_id']; s=ss[sid]; options=[]
        for e in ee[sid]:
            if not e['phu_hop']: continue
            row,base,stress,delay=evaluate_safe(c,pd[e['ma_san_pham']],s,ww[c['sme_id']],ar[c['sme_id']],orders[c['sme_id']],doc[c['sme_id']]); options.append(row)
            for scenario,series in [('base',base),('inflow_minus5_outflow_plus5',stress),('named_receipts_delay14',delay)]:
                simulations.extend(dict(case_id=sid,ma_san_pham=row['ma_san_pham'],scenario=scenario,**x) for x in series)
        options.sort(key=lambda x:(-x['diem'],x['chi_phi_uoc_tinh_vnd'],x['ngay_giai_ngan_gia_dinh'],x['ma_san_pham'])); ev.extend(options)
        valid=[x for x in options if x['dat_danh_gia_so_bo']]; choice=(valid or [None])[0]; need=s['nhu_cau_von_btc_vnd']
        if not need: decision='khong_can_von'; choice=None
        elif s['thieu_hut_co_cau']: decision='khong_nen_vay_thieu_hut_co_cau'; choice=None
        elif choice: decision='phuong_an_co_dieu_kien_rm_xac_minh'
        else: decision='chua_co_phuong_an_an_toan_du_bang_chung'
        vp=[x for x in valid if x['nha_cung_cap']=='VPBank']; v=vp[0] if vp and choice else None; vp_compare=next((x for x in options if x['nha_cung_cap']=='VPBank'),None); vp_elig=[e for e in ee[sid] if e['nha_cung_cap']=='VPBank' and e['trong_pham_vi']]; vp_block='; '.join(e['ma_san_pham']+': '+e['ly_do'] for e in vp_elig if not e['phu_hop'])
        action='Giảm chi phí, cải thiện biên gộp, thu hồi công nợ; không dùng vay để bù lỗ liên tục.' if s['thieu_hut_co_cau'] else ('Theo dõi dòng tiền; chưa cần vay.' if not need else 'Đàm phán giãn hạn nhà cung cấp, thu công nợ sớm, bổ sung vốn chủ hoặc giảm quy mô; xác minh khả năng thực hiện.')
        decisions.append(dict(case_id=sid,pham_vi=c['pham_vi_tu_van'],nhu_cau_von_btc_vnd=need,quyet_dinh_so_bo=decision,so_sp_dat_phu_luc_A=len(options),so_sp_dat_danh_gia=len(valid),san_pham_de_xuat=choice['ma_san_pham'] if choice else '',so_tien_vnd=choice['so_tien_tai_tro_vnd'] if choice else 0,phan_nhu_cau_chua_bu_vnd=max(0,need-(choice['so_tien_tai_tro_vnd'] if choice else 0)),chi_phi_vnd=choice['chi_phi_uoc_tinh_vnd'] if choice else '',nguon_tra_no=choice['nguon_tra_no_tham_chieu'] if choice else '',ngay_tra_no=choice['ngay_tra_no_tham_chieu'] if choice else '',kip_tien_do=choice['kip_tien_do'] if choice else '',phuong_an_vpbank=v['ma_san_pham'] if v else '',vpbank_du_dieu_kien='|'.join(e['ma_san_pham'] for e in vp_elig if e['phu_hop']),vpbank_ly_do_loai=vp_block,phuong_an_phi_tin_dung=action,ho_so_chung_con_thieu='|'.join(x['ten_ho_so'] for x in doc[sid] if x['trang_thai']=='thieu'),trang_thai='DRAFT_RM_REVIEW_REQUIRED',loan_approved=0,customer_visible=0,can_rm_xac_minh=1,repayment_sources=choice['repayment_sources'] if choice else '',repayment_source_total_vnd=choice['repayment_source_total_vnd'] if choice else '',post_min_balance_vnd=choice['post_min_balance_vnd'] if choice else '',repayment_week_balance_vnd=choice['repayment_week_balance_vnd'] if choice else '',stress_risk=choice['stress_risk'] if choice else '',product_docs_to_verify=choice['product_docs_to_verify'] if choice else '',document_status=choice['document_status'] if choice else 'NOT_APPLICABLE',vpbank_safety_blockers='; '.join(x['ma_san_pham']+': '+x['safety_blockers'] for x in options if x['nha_cung_cap']=='VPBank' and x['safety_blockers']),vpbank_cost_vnd=v['chi_phi_uoc_tinh_vnd'] if v else '',vpbank_amount_vnd=v['so_tien_tai_tro_vnd'] if v else '',top_potential_product=options[0]['ma_san_pham'] if need and options else '',top_potential_blockers=options[0]['safety_blockers'] if need and options else '',vpbank_comparison_only=vp_compare['ma_san_pham'] if need and vp_compare else '',vpbank_comparison_blockers=vp_compare['safety_blockers'] if need and vp_compare else '',stress_mitigation_required=choice['stress_risk'] if choice else '',vpbank_condition_better='So sánh chi phí, tốc độ, tài sản và xác minh điều kiện thực tế; không ưu tiên ngân hàng mặc định.' if v else ''))
    write(O/'post_financing_simulations.csv',simulations); write(O/'financing_evaluations_draft.csv',ev); write(O/'recommendations_draft.csv',decisions)
    demo={'SME0009','SME1091','SME0007','SME1350'}; write(O/'demo_4_cases_forecast.csv',[s for s in summaries if s['case_id'] in demo]); write(O/'demo_4_cases_eligibility.csv',[x for x in elig if x['case_id'] in demo and x['trong_pham_vi']]); write(O/'demo_4_cases_evaluations.csv',[x for x in ev if x['case_id'] in demo]); write(O/'demo_4_cases_recommendations.csv',[x for x in decisions if x['case_id'] in demo])
    return cases,products,summaries,detail,elig,ct,et,ev,decisions
if __name__=='__main__': run()
