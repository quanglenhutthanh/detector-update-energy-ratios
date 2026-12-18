# Order-of-magnitude energy budget, MCU-only (sensor energy excluded => favourable to on-device CL)
import itertools
nJ_per_MAC = (1.0, 4.0)          # ESP32-S3 240 MHz, plain-C float: ~10-20 ns/MAC x ~0.1-0.2 W incremental
EXPF_MAC = 20
cases = {
 # name: (infer_MAC/sample, feat_MAC/sample, update_MAC head, update_MAC tinyol, n_stream, n_drift, seconds between samples)
 "Gas (36 months, ~1.9 h per sample)": (10432, 0, 1046400+15360*EXPF_MAC, 99840+768*EXPF_MAC, 13465, 9, 36*30.4*86400/13910),
 "CWRU (12 kHz, window 1024 = 85 ms)": (6464, 794624/128, 1744000+25600*EXPF_MAC, 166400+1280*EXPF_MAC, 4013, 3, 1024/12000),
}
floors = {"deep sleep chip ~26 uW": 26e-6, "light sleep ~0.8 mW": 0.8e-3, "active idle ~100 mW": 0.1}
for name,(inf,feat,uh,ut,n,nd,dt) in cases.items():
    T = n*dt
    print(f"\n== {name}: stream {n} samples, real time ~ {T/86400:.3g} days")
    for e in nJ_per_MAC:
        Ei = (inf+feat)*e*1e-9; Eh = uh*e*1e-9; Et = ut*e*1e-9
        print(f"  [{e} nJ/MAC] E_i={Ei*1e6:.1f} uJ  E_u head={Eh*1e3:.2f} mJ  TinyOL={Et*1e3:.3f} mJ  E_u/E_i head={Eh/Ei:.0f} TinyOL={Et/Ei:.0f}")
        for pol,nu in (("oracle/triggered", nd), ("periodic200", n//200)):
            Eupd = nu*Eh; Einf = n*Ei
            s = f"    {pol:17s}: total E_u head={Eupd*1e3:7.1f} mJ, total inference={Einf*1e3:7.1f} mJ"
            for fl,P in floors.items():
                s += f" | /{fl.split()[0]+' '+fl.split()[1]}: {Eupd/(P*T+Einf+Eupd)*100:.2g}%"
            print(s)
        dP = (n//200 - nd)*Eh
        print(f"    difference periodic200 - triggered (head) = {dP*1e3:.1f} mJ ~ {dP/Ei:.0f} inferences ~ {dP/(26e-6)/3600:.2g} h deep sleep, {dP/0.8e-3/60:.2g} min light sleep")
