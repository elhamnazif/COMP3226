"""Plot actual grouped results from the existing isolated API evaluator."""
import argparse
import csv
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True)
    root = Path(parser.parse_args().input)
    with (root/'sweep_group_summary.csv').open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    keyed = {(float(r['policy_rate']), int(r['burst']), r['mode'], r['workload']): r for r in rows}
    rates, bursts = [1, 5, 10], [5, 20]
    cells = [(r, b) for r in rates for b in bursts]
    def value(r, b, mode, work, metric):
        raw = keyed.get((r,b,mode,work), {}).get(metric, '')
        return float(raw) if raw else float('nan')
    plt.rcParams.update({'font.size':10, 'svg.fonttype':'none'})
    fig, axes = plt.subplots(2,2,figsize=(12,8))
    for ax, work, metric, title in [
        (axes[0,0],'normal','success_percent_mean','Protected: normal API acceptance (%)'),
        (axes[0,1],'burst','rejection_percent_mean','Protected: burst HTTP 429 (%)')]:
        matrix = np.array([[value(r,b,'rate_only',work,metric) for b in bursts] for r in rates])
        plot = ax.imshow(matrix, vmin=0, vmax=100, cmap='Blues', aspect='auto')
        for i in range(len(rates)):
            for j in range(len(bursts)):
                v=matrix[i,j]
                ax.text(j,i,f'{v:.1f}' if np.isfinite(v) else 'n/a',ha='center',va='center',color='white' if v>55 else 'black')
        ax.set(xticks=range(2),xticklabels=bursts,yticks=range(3),yticklabels=rates,xlabel='Burst capacity (tokens)',ylabel='Refill rate (tokens/s)',title=title)
        fig.colorbar(plot,ax=ax)
    for ax,work,metric,title,ylabel in [
        (axes[1,0],'burst','success_rps','Burst: admitted throughput','Successful responses/s'),
        (axes[1,1],'normal','success_p95_ms','Normal: accepted-response latency','Mean run p95 (ms)')]:
        x=np.arange(len(cells))
        for offset,mode,label in [(-.18,'baseline','Baseline'),(.18,'rate_only','Rate limiting')]:
            y=[value(r,b,mode,work,metric+'_mean') for r,b in cells]
            errors=[value(r,b,mode,work,metric+'_ci95_halfwidth') for r,b in cells]
            errors=[e if np.isfinite(e) else 0 for e in errors]
            ax.bar(x+offset,y,width=.36,yerr=errors,capsize=3,label=label)
        ax.set(xticks=x,xticklabels=[f'R={r}\nB={b}' for r,b in cells],ylabel=ylabel,title=title)
        ax.legend()
    fig.suptitle('Controlled API rate-limiting sweep; error bars: 95% CI across run summaries')
    fig.tight_layout()
    for extension in ['svg','pdf','png']:
        fig.savefig(root/('parameter_sweep.'+extension),dpi=300)
    plt.close(fig)
    print('Saved parameter_sweep.svg, .pdf and .png from actual measurements.')


if __name__ == '__main__':
    main()
