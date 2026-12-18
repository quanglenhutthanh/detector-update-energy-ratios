"""EXPLORATORY (done after seeing model_check.csv; registration §7). Changes no registered definition or threshold
and overwrites no registered output.
Separates the contribution of detector energy to the empirical rho: rho_emp with E_d = 0, and the share of E_d in E_trig.
Run from the package root:
  python3 03_code/host_analysis/explore_rho_without_detector_energy.py > 03_code/host_analysis/results/explore_rho_without_detector_energy.txt
(optional argument 1: path of model_check.csv)"""
import csv, sys
path = sys.argv[1] if len(sys.argv) > 1 else '03_code/host_analysis/results/model_check.csv'
rows = [x for x in csv.DictReader(open(path)) if x['variant'] == 'primary']
print('dataset,strategy,detector,rho_emp,rho_emp_Ed0,share_Ed_in_Etrig,rho_pred,rho_pred_Ed0,T_l_emp,acc_trig,frontier_lo,frontier_hi')
for x in rows:
    Eu, Ed = float(x['E_u_mJ']), float(x['E_d_mJ']); ue, pr = float(x['upd_rate_emp']), float(x['periodic_rate_same_acc'])
    print(','.join([x['dataset'], x['strategy'], x['detector'], '%.3f' % float(x['rho_emp']), '%.3f' % (ue / pr),
                    '%.3f' % (Ed / (Ed + Eu * ue)), '%.3f' % float(x['rho_pred']),
                    '%.3f' % (float(x['rho_pred']) - Ed * float(x['T_l_pred']) / Eu), '%.0f' % float(x['T_l_emp']),
                    '%.3f' % float(x['acc_trig']), '%.3f' % float(x['frontier_acc_lo']), '%.3f' % float(x['frontier_acc_hi'])]))
