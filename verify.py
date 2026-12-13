"""Independent output checks; practice labels are used for tests only."""
from engine import *

def verify():
    s=read(O/'du_doan_nhu_cau_von_1350_cases.csv'); w=read(O/'chi_tiet_so_du_26_tuan_1350_cases.csv'); e=read(O/'eligibility_all_pairs.csv'); c=read(O/'practice_cashflow_results.csv'); p=read(O/'practice_eligibility_results.csv'); r=read(O/'recommendations_draft.csv'); ev=read(O/'financing_evaluations_draft.csv'); raw=read(D/'weekly_cashflow_forecast.csv'); checks=[]; cases=read(D/'working_capital_cases.csv'); products=read(D/'financing_products.csv'); expected_scope=sum(in_scope(c,p) for c in cases for p in products); expected_ids={x['case_id'] for x in cases}
    def check(name,ok): checks.append({'test':name,'passed':bool(ok)})
    check('unique cases match input',len(s)==len(expected_ids) and {x['case_id'] for x in s}==expected_ids)
    check('unique weeks match input',len(w)==len({(x['case_id'],x['tuan']) for x in w})==len(cases)*26)
    check('each case has weeks 1..26',all(sorted(n(x,'tuan') for x in g)==list(range(1,27)) for g in groups(w).values()))
    ri={(x['sme_id'],x['tuan']):x for x in raw}; check('raw balances and flows agree',all(all(x[k]==ri[x['sme_id'],x['tuan']][k] for k in ['so_du_dau_vnd','so_du_cuoi_vnd','thu_ky_vong_vnd','chi_ky_vong_vnd']) for x in w))
    check('unique product pairs match input',len(e)==len({(x['case_id'],x['ma_san_pham']) for x in e})==len(cases)*len(products))
    check('in scope count matches input',sum(n(x,'trong_pham_vi') for x in e)==expected_scope)
    check('no eligible outside scope',all(n(x,'trong_pham_vi') for x in e if n(x,'phu_hop')))
    check('all ten rule flags consistent',all(n(x,'phu_hop')==int(all(n(x,f'R{i:02d}_pass') for i in range(1,11))) for x in e))
    check('50/50 practice cashflow',len(c)==50 and all(n(x,'passed') for x in c))
    check('684/684 practice eligibility',len(p)==684 and all(n(x,'passed') for x in p))
    check('BRD buffer gap formula',all(n(x,'nhu_cau_von_brd25_vnd')==max(0,n(x,'muc_an_toan_brd25_vnd')-n(x,'so_du_thap_nhat_vnd')) for x in s))
    check('no duplicate decisions',len(r)==len({x['case_id'] for x in r})==len(cases))
    ed={(x['case_id'],x['ma_san_pham']):x for x in e}; vd={(x['case_id'],x['ma_san_pham']):x for x in ev}
    check('draft uses only eligible products',all(n(ed[x['case_id'],x['san_pham_de_xuat']],'phu_hop') and n(vd[x['case_id'],x['san_pham_de_xuat']],'dat_danh_gia_so_bo') for x in r if x['san_pham_de_xuat']))
    check('no zero need or structural case receives draft loan',all(not x['san_pham_de_xuat'] for x in r if n(x,'nhu_cau_von_btc_vnd')==0 or x['case_id'] in {a['case_id'] for a in s if n(a,'thieu_hut_co_cau')}))
    check('draft only, no approval',all(x['trang_thai']=='DRAFT_RM_REVIEW_REQUIRED' and x['loan_approved']=='0' for x in r))
    selected=[vd[x['case_id'],x['san_pham_de_xuat']] for x in r if x['san_pham_de_xuat']]
    sm={x['case_id']:x for x in s}
    check('selected full coverage',all(n(x,'so_tien_tai_tro_vnd')>=n(x,'nhu_cau_vnd') for x in selected))
    check('selected within strict tenor and deadline',all(n(x,'so_ngay_su_dung_von')<=n(x,'ky_han_toi_da_ngay') and x['ngay_giai_ngan_gia_dinh']<=x['ngay_chi_dung_de_tinh'] and n(x,'kip_tien_do') for x in selected))
    check('selected named sources cover principal plus cost',all(x['repayment_sources'] and n(x,'repayment_source_total_vnd')>=n(x,'repayment_total_vnd') for x in selected))
    check('selected simulated balance always at least buffer',all(n(x,'post_min_balance_vnd')>=n(sm[x['case_id']],'muc_an_toan_btc_vnd') and n(x,'post_negative_weeks')==0 for x in selected))
    check('no customer publication or loan approval',all(x['customer_visible']=='0' and x['loan_approved']=='0' and x['can_rm_xac_minh']=='1' for x in r))
    check('all selected have product document review',all(x['product_docs_to_verify'] and x['document_status']=='CONDITIONAL_DOCUMENTS_REQUIRED' for x in selected))
    check('stress risk is never hidden',all(x['stress_risk']=='0' or x['safety_status']=='CONDITIONAL_STRESS_MITIGATION_AND_RM_REVIEW' for x in selected))
    check('six V1 unsafe profiles not selected or corrected',all(n(x,'post_negative_weeks')==0 for x in selected if x['case_id'] in {'SME0823','SME1070','SME1305','SME1324','SME1325','SME1326'}))
    # Independently reconcile simulation cash movement and schedule on selected options.
    selected_map={(x['case_id'],x['ma_san_pham']):x for x in selected}; sw=defaultdict(list)
    with open(O/'post_financing_simulations.csv',encoding='utf-8-sig',newline='') as f:
        for x in csv.DictReader(f):
            key=(x['case_id'],x['ma_san_pham'])
            if key in selected_map and x['scenario']=='base': sw[key].append(x)
    okay=set(sw)==set(selected_map)
    for key,rows in sw.items():
        x=selected_map[key]; b=n(sm[key[0]],'tien_kha_dung_dau_ky_vnd'); okay &= [n(a,'tuan') for a in rows]==list(range(1,27))
        for a in rows:
            b+=n(a,'inflow_vnd')-n(a,'outflow_vnd')+n(a,'disbursement_vnd')-n(a,'principal_vnd')-n(a,'interest_and_fee_vnd'); okay &= b==n(a,'balance_vnd')
        okay &= sum(n(a,'disbursement_vnd') for a in rows)==sum(n(a,'principal_vnd') for a in rows)==n(x,'so_tien_tai_tro_vnd') and sum(n(a,'interest_and_fee_vnd') for a in rows)==n(x,'chi_phi_uoc_tinh_vnd')
        okay &= b==n(sm[key[0]],'so_du_cuoi_tuan_26_vnd')-n(x,'chi_phi_uoc_tinh_vnd')
    check('independent simulation ledger reconciliation',okay)
    # Reconcile the submitted original CSVs; compare columns present in original only.
    reconciliation=[]; diffs=[]
    for f,new,keys in [('du_doan_nhu_cau_von_1350_cases.csv',s,['case_id']),('chi_tiet_so_du_26_tuan_1350_cases.csv',w,['case_id','tuan'])]:
        old=read(ROOT/'original_outputs'/f); ix={tuple(x[k] for k in keys):x for x in new}
        for k in old[0]:
            bad=[x for x in old if x[k]!=ix[tuple(x[z] for z in keys)][k]]; reconciliation.append(dict(file=f,column=k,total=len(old),matched=len(old)-len(bad),different=len(bad)))
            for x in bad: diffs.append(dict(file=f,case_id=x['case_id'],column=k,original=x[k],recalculated=ix[tuple(x[z] for z in keys)][k]))
    write(O/'original_csv_reconciliation.csv',reconciliation); write(O/'original_csv_differences.csv',diffs or [{'file':'','case_id':'','column':'','original':'','recalculated':''}]); check('only expected two BRD differences',len(diffs)==2 and {x['case_id'] for x in diffs}=={'SME0119','SME0293'} and all(x['column']=='nhu_cau_von_brd25_vnd' for x in diffs))
    reason_diff=[x for x in p if not n(x,'reason_exact')]; write(O/'practice_reason_differences.csv',reason_diff)
    report=dict(tests=checks,passed=sum(x['passed'] for x in checks),total=len(checks),cashflow=dict(passed=sum(n(x,'passed') for x in c),total=len(c)),eligibility=dict(passed=sum(n(x,'passed') for x in p),total=len(p),tp=sum(x['expected']==x['actual']=='1' for x in p),tn=sum(x['expected']==x['actual']=='0' for x in p),fp=sum(x['expected']=='0' and x['actual']=='1' for x in p),fn=sum(x['expected']=='1' and x['actual']=='0' for x in p),reason_exact=sum(n(x,'reason_exact') for x in p)),cases=len(s),weeks=len(w),all_pairs=len(e),in_scope_pairs=sum(n(x,'trong_pham_vi') for x in e),eligible_pairs=sum(n(x,'phu_hop') for x in e),factual_shortage_cases=sum(n(x,'tham_hut_thuc_te_vnd')>0 for x in s),buffer_only_cases=sum(n(x,'tham_hut_thuc_te_vnd')==0 and n(x,'nhu_cau_von_btc_vnd')>0 for x in s),structural_deficit_cases=sum(n(x,'thieu_hut_co_cau') for x in s),total_funding_need_vnd=sum(n(x,'nhu_cau_von_btc_vnd') for x in s),total_factual_deficit_vnd=sum(n(x,'tham_hut_thuc_te_vnd') for x in s),decision_counts=dict(Counter(x['quyet_dinh_so_bo'] for x in r)),selected_candidates=len(selected),selected_negative_weeks=sum(n(x,'post_negative_weeks') for x in selected),selected_stress_risk=sum(n(x,'stress_risk') for x in selected),blocker_counts=dict(Counter(y for x in ev for y in x['safety_blockers'].split('|') if y)))
    (O/'verification_log.txt').write_text('\n'.join(('PASS ' if x['passed'] else 'FAIL ')+x['test'] for x in checks)+'\n',encoding='utf-8'); (O/'test_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8'); print(json.dumps(report,ensure_ascii=False,indent=2)); return all(x['passed'] for x in checks)
if __name__=='__main__': raise SystemExit(0 if verify() else 1)
