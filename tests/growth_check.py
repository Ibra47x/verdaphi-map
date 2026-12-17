import json, sys, math
import numpy as np
from scipy.spatial import cKDTree
A = {f['id']: f for f in json.load(open(sys.argv[1]))['files']}
Bd = json.load(open(sys.argv[2])); B = {f['id']: f for f in Bd['files']}
old = [i for i in A if i in B]; new = [i for i in B if i not in A]
mv = [math.dist(A[i]['pos'], B[i]['pos']) for i in old]
grp = sum(1 for i in old if A[i]['community'] != B[i]['community'])
sun = [math.dist(A[i]['posSun'], B[i]['posSun']) for i in old]
P = np.array([B[i]['posSun'][:2] for i in B]); d = cKDTree(P).query(P, k=2)[0][:, 1]
Pm = np.array([B[i]['pos'] for i in B]); dm = cKDTree(Pm).query(Pm, k=2)[0][:, 1]
idx = {k: j for j, k in enumerate(B)}
print(f"old files {len(old)}, new files {len(new)}")
print(f"map: largest move of an old file {max(mv):.4f}; old files that changed group {grp}; closest new file to another {min(dm[idx[i]] for i in new)/np.median(dm):.2f} of the usual gap")
print(f"sunflower: old files unmoved {100*sum(1 for s in sun if s < 1e-9)/len(sun):.1f}%, median move of the rest {np.median([s for s in sun if s >= 1e-9] or [0]):.4f} (field width {np.ptp(P[:,0]):.2f}); closest pair {d.min()/np.median(d):.2f} of the usual gap")
