f="$1"
echo "== $f"; tr -d '\n' < "$f.meta.json" 2>/dev/null; echo
cut -c1-2 "$f" | sort | uniq -c | sort -rn | head -6
grep -a '^V,' "$f" | awk -F, '{v=int($3/8)*0.004; s+=v; n++; if(mn==""||v<mn)mn=v; if(v>mx)mx=v} END{if(n)printf "V: n=%d mean=%.4f V min=%.3f max=%.3f\n",n,s/n,mn,mx; else print "V: none"}'
grep -a '^S,' "$f" | awk -F, 'NR==1{t0=$2} $2>t0+500000{s+=$3; q+=$3*$3; n++; if(mn==""||$3<mn)mn=$3; if($3>mx)mx=$3} END{if(n){m=s/n; printf "S: n=%d mean=%.3f LSB (%.3f mA nominal) sd=%.2f min=%d max=%d\n",n,m,m*0.1,sqrt(q/n-m*m),mn,mx}}'
grep -a '^T,' "$f" | tail -1
echo "errlines: $(grep -a -c '^\[' "$f")"
