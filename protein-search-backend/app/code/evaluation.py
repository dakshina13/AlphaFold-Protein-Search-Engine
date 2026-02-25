import math
from scipy.stats import ttest_rel


def load_qrels(path):
    qrels = {}

    f = open(path, "r", encoding="utf-8")
    first_line = True
    for line in f:
        line = line.strip()
        if not line:
            continue
        if first_line:
            first_line = False
            if line.lower().startswith("query_id"):
                continue

        parts = line.split(",")
        qid = int(parts[0])
        doc_id = int(parts[1])
        rel = int(parts[2])

        if rel <= 0:
            continue

        if qid not in qrels:
            qrels[qid] = {}
        qrels[qid][doc_id] = rel

    f.close()
    return qrels


def load_system_results(path):
    results = {}

    f = open(path, "r", encoding="utf-8")
    first_line = True
    for line in f:
        line = line.strip()
        if not line:
            continue
        if first_line:
            first_line = False
            if line.lower().startswith("system_number"):
                continue

        parts = line.split(",")
        system_id = int(parts[0])
        query_id = int(parts[1])
        doc_id = int(parts[2])
        rank = int(parts[3])

        if system_id not in results:
            results[system_id] = {}
        if query_id not in results[system_id]:
            results[system_id][query_id] = []

        results[system_id][query_id].append((rank, doc_id))

    f.close()

    for system_id in results:
        for query_id in results[system_id]:
            lst = results[system_id][query_id]
            lst.sort(key=lambda x: x[0])
    return results


def precision_at_k(retrieved_docs, relevant_docs, k):
    top_k = retrieved_docs[:k]
    rel_count = 0
    i = 0
    while i < len(top_k):
        doc_id = top_k[i]
        if doc_id in relevant_docs:
            rel_count += 1
        i += 1

    return float(rel_count) / float(k)


def recall_at_k(retrieved_docs, relevant_docs, k):
    if len(relevant_docs) == 0:
        return 0.0

    top_k = retrieved_docs[:k]
    rel_count = 0
    i = 0
    while i < len(top_k):
        doc_id = top_k[i]
        if doc_id in relevant_docs:
            rel_count += 1
        i += 1

    return float(rel_count) / float(len(relevant_docs))


def r_precision(retrieved_docs, relevant_docs):
    R = len(relevant_docs)
    if R == 0:
        return 0.0

    top_R = retrieved_docs[:R]
    rel_count = 0
    i = 0
    while i < len(top_R):
        doc_id = top_R[i]
        if doc_id in relevant_docs:
            rel_count += 1
        i += 1

    return float(rel_count) / float(R)


def average_precision(retrieved_docs, relevant_docs):
    R = len(relevant_docs)
    if R == 0:
        return 0.0

    rel_so_far = 0
    sum_precisions = 0.0

    i = 0
    while i < len(retrieved_docs):
        doc_id = retrieved_docs[i]
        if doc_id in relevant_docs:
            rel_so_far += 1
            precision_here = float(rel_so_far) / float(i + 1)
            sum_precisions += precision_here
        i += 1

    return float(sum_precisions) / float(R)


# --- nDCG helpers ---

def dcg_at_k(retrieved_docs, rel_dict, k):
    # DCG_k = rel_1 + sum_{i=2..k} rel_i / log2(i)
    dcg = 0.0
    i = 1
    while i <= k and i <= len(retrieved_docs):
        doc_id = retrieved_docs[i - 1]
        rel = rel_dict.get(doc_id, 0)
        if rel > 0:
            if i == 1:
                dcg += rel
            else:
                dcg += rel / math.log(i, 2)
        i += 1
    return dcg


def ideal_dcg_at_k(rel_dict, k):
    if not rel_dict:
        return 0.0

    # sort all relevance grades descending
    rels = []
    for doc_id in rel_dict:
        rels.append(rel_dict[doc_id])
    rels.sort(reverse=True)

    idcg = 0.0
    i = 1
    while i <= k and i <= len(rels):
        rel = rels[i - 1]
        if rel > 0:
            if i == 1:
                idcg += rel
            else:
                idcg += rel / math.log(i, 2)
        i += 1
    return idcg


def ndcg_at_k(retrieved_docs, rel_dict, k):
    idcg = ideal_dcg_at_k(rel_dict, k)
    if idcg == 0.0:
        return 0.0
    dcg = dcg_at_k(retrieved_docs, rel_dict, k)
    return dcg / idcg


# --- metric aggregators ---


def compute_p_at_10(results, qrels, k=10):
    per_system = {}

    for system_id in sorted(results.keys()):
        system_queries = results[system_id]
        per_query = {}
        sum_p = 0.0
        count_q = 0

        for query_id in sorted(system_queries.keys()):
            ranked_pairs = system_queries[query_id]
            retrieved_docs = []
            j = 0
            while j < len(ranked_pairs):
                retrieved_docs.append(ranked_pairs[j][1])
                j += 1

            relevant_docs = qrels.get(query_id, {})

            p10 = precision_at_k(retrieved_docs, relevant_docs, k)
            per_query[query_id] = p10
            sum_p += p10
            count_q += 1

        if count_q > 0:
            mean_p = sum_p / float(count_q)
        else:
            mean_p = 0.0

        per_system[system_id] = {
            "per_query": per_query,
            "mean": mean_p,
        }

    return per_system


def compute_r_at_50(results, qrels, k=50):
    per_system = {}

    for system_id in sorted(results.keys()):
        system_queries = results[system_id]
        per_query = {}
        sum_r = 0.0
        count_q = 0

        for query_id in sorted(system_queries.keys()):
            ranked_pairs = system_queries[query_id]
            retrieved_docs = []
            j = 0
            while j < len(ranked_pairs):
                retrieved_docs.append(ranked_pairs[j][1])
                j += 1

            relevant_docs = qrels.get(query_id, {})

            r50 = recall_at_k(retrieved_docs, relevant_docs, k)
            per_query[query_id] = r50
            sum_r += r50
            count_q += 1

        if count_q > 0:
            mean_r = sum_r / float(count_q)
        else:
            mean_r = 0.0

        per_system[system_id] = {
            "per_query": per_query,
            "mean": mean_r,
        }

    return per_system


def compute_r_precision(results, qrels):
    per_system = {}

    for system_id in sorted(results.keys()):
        system_queries = results[system_id]
        per_query = {}
        sum_rp = 0.0
        count_q = 0

        for query_id in sorted(system_queries.keys()):
            ranked_pairs = system_queries[query_id]
            retrieved_docs = []
            j = 0
            while j < len(ranked_pairs):
                retrieved_docs.append(ranked_pairs[j][1])
                j += 1

            relevant_docs = qrels.get(query_id, {})

            rp = r_precision(retrieved_docs, relevant_docs)
            per_query[query_id] = rp
            sum_rp += rp
            count_q += 1

        if count_q > 0:
            mean_rp = sum_rp / float(count_q)
        else:
            mean_rp = 0.0

        per_system[system_id] = {
            "per_query": per_query,
            "mean": mean_rp,
        }

    return per_system


def compute_average_precision(results, qrels):
    per_system = {}

    for system_id in sorted(results.keys()):
        system_queries = results[system_id]
        per_query = {}
        sum_ap = 0.0
        count_q = 0

        for query_id in sorted(system_queries.keys()):
            ranked_pairs = system_queries[query_id]
            retrieved_docs = []
            j = 0
            while j < len(ranked_pairs):
                retrieved_docs.append(ranked_pairs[j][1])
                j += 1

            relevant_docs = qrels.get(query_id, {})

            ap = average_precision(retrieved_docs, relevant_docs)
            per_query[query_id] = ap
            sum_ap += ap
            count_q += 1

        if count_q > 0:
            mean_ap = sum_ap / float(count_q)
        else:
            mean_ap = 0.0

        per_system[system_id] = {
            "per_query": per_query,
            "mean": mean_ap,
        }

    return per_system


def compute_ndcg_at_k(results, qrels, k):
    per_system = {}

    for system_id in sorted(results.keys()):
        system_queries = results[system_id]
        per_query = {}
        sum_ndcg = 0.0
        count_q = 0

        for query_id in sorted(system_queries.keys()):
            ranked_pairs = system_queries[query_id]
            retrieved_docs = []
            j = 0
            while j < len(ranked_pairs):
                retrieved_docs.append(ranked_pairs[j][1])
                j += 1

            rel_dict = qrels.get(query_id, {})

            ndcg = ndcg_at_k(retrieved_docs, rel_dict, k)
            per_query[query_id] = ndcg
            sum_ndcg += ndcg
            count_q += 1

        if count_q > 0:
            mean_ndcg = sum_ndcg / float(count_q)
        else:
            mean_ndcg = 0.0

        per_system[system_id] = {
            "per_query": per_query,
            "mean": mean_ndcg,
        }

    return per_system
    
# --- Compare different results between two systems ---

def get_common_query_scores(metric_dict, sys_a, sys_b):
    """
    Given a metric dictionary like all_p[system_id] = {"per_query": {...}, "mean": ...},
    return aligned per-query score lists for two systems.
    """
    per_query_a = metric_dict[sys_a]["per_query"]
    per_query_b = metric_dict[sys_b]["per_query"]

    # Make sure we use the same query order for both systems
    common_qids = sorted(set(per_query_a.keys()) & set(per_query_b.keys()))

    scores_a = [per_query_a[qid] for qid in common_qids]
    scores_b = [per_query_b[qid] for qid in common_qids]

    return common_qids, scores_a, scores_b


def run_ttests(all_p, all_r, all_rp, all_ap, all_ndcg10, all_ndcg20):
    """
    Run paired two-tailed t-tests for the metric/system pairs we care about.
    """

    # (label, metric_dict, system_A, system_B)
    tests = [
        ("P@10",     all_p,      3, 1),  # system 3 vs 1 for P@10
        ("R@50",     all_r,      2, 1),  # system 2 vs 1 for R@50
        ("R-prec",   all_rp,     3, 1),  # system 3 vs 1 for r-precision
        ("AP",       all_ap,     3, 6),  # system 3 vs 6 for AP
        ("nDCG@10",  all_ndcg10, 3, 6),  # system 3 vs 6 for nDCG@10
        ("nDCG@20",  all_ndcg20, 3, 6),  # system 3 vs 6 for nDCG@20
    ]

    print("\n=== Paired t-tests over per-query scores (two-tailed) ===")
    for label, metric_dict, sys_a, sys_b in tests:
        qids, scores_a, scores_b = get_common_query_scores(metric_dict, sys_a, sys_b)
        t_stat, p_val = ttest_rel(scores_a, scores_b)
        print(
            f"{label}: system {sys_a} vs {sys_b} "
            f"(n={len(qids)} queries) -> t = {t_stat:.4f}, p = {p_val:.4f}"
        )
    print("=========================================================\n")



def evaluation_start():
    # CHANGE FILE PATH TO PROPER NAMES
    system_results_path = "ttdssystemresults.csv"
    qrels_path = "qrels.csv"
    p_k = 10
    r_k = 50

    qrels = load_qrels(qrels_path)
    results = load_system_results(system_results_path)

    all_p = compute_p_at_10(results, qrels, p_k)
    all_r = compute_r_at_50(results, qrels, r_k)
    all_rp = compute_r_precision(results, qrels)
    all_ap = compute_average_precision(results, qrels)
    all_ndcg10 = compute_ndcg_at_k(results, qrels, 10)
    all_ndcg20 = compute_ndcg_at_k(results, qrels, 20)

    # ---- WRITE ir_eval.csv in the exact required format ----
    out_path = "ir_eval.csv"
    f = open(out_path, "w", encoding="utf-8")
    f.write("system_number,query_number,P@10,R@50,r-precision,AP,nDCG@10,nDCG@20\n")

    for system_id in sorted(results.keys()):
        p_info = all_p.get(system_id, {"per_query": {}, "mean": 0.0})
        r_info = all_r.get(system_id, {"per_query": {}, "mean": 0.0})
        rp_info = all_rp.get(system_id, {"per_query": {}, "mean": 0.0})
        ap_info = all_ap.get(system_id, {"per_query": {}, "mean": 0.0})
        nd10_info = all_ndcg10.get(system_id, {"per_query": {}, "mean": 0.0})
        nd20_info = all_ndcg20.get(system_id, {"per_query": {}, "mean": 0.0})

        per_query_p = p_info["per_query"]
        per_query_r = r_info["per_query"]
        per_query_rp = rp_info["per_query"]
        per_query_ap = ap_info["per_query"]
        per_query_nd10 = nd10_info["per_query"]
        per_query_nd20 = nd20_info["per_query"]

        print("System", system_id)
        for qid in sorted(results[system_id].keys()):
            p_val = per_query_p.get(qid, 0.0)
            r_val = per_query_r.get(qid, 0.0)
            rp_val = per_query_rp.get(qid, 0.0)
            ap_val = per_query_ap.get(qid, 0.0)
            nd10_val = per_query_nd10.get(qid, 0.0)
            nd20_val = per_query_nd20.get(qid, 0.0)

            line = "%d,%d,%.3f,%.3f,%.3f,%.3f,%.3f,%.3f\n" % (
                system_id,
                qid,
                p_val,
                r_val,
                rp_val,
                ap_val,
                nd10_val,
                nd20_val,
            )
            f.write(line)
            p_val = per_query_p.get(qid, 0.0)
            r_val = per_query_r.get(qid, 0.0)
            rp_val = per_query_rp.get(qid, 0.0)
            ap_val = per_query_ap.get(qid, 0.0)
            nd10_val = per_query_nd10.get(qid, 0.0)
            nd20_val = per_query_nd20.get(qid, 0.0)
            print(
                "  Query %2d: P@%d = %.3f   R@%d = %.3f   R-Prec = %.3f   AP = %.3f   nDCG@10 = %.3f   nDCG@20 = %.3f"
                % (qid, p_k, p_val, r_k, r_val, rp_val, ap_val, nd10_val, nd20_val)
            )
        print("  Mean P@%d: %.3f" % (p_k, p_info["mean"]))
        print("  Mean R@%d: %.3f" % (r_k, r_info["mean"]))
        print("  Mean R-Prec: %.3f" % (rp_info["mean"]))
        print("  Mean AP: %.3f" % (ap_info["mean"]))
        print("  Mean nDCG@10: %.3f" % (nd10_info["mean"]))
        print("  Mean nDCG@20: %.3f" % (nd20_info["mean"]))
        print("-" * 40)

        # Mean row for this system
        mean_p = p_info["mean"]
        mean_r = r_info["mean"]
        mean_rp = rp_info["mean"]
        mean_ap = ap_info["mean"]
        mean_nd10 = nd10_info["mean"]
        mean_nd20 = nd20_info["mean"]

        mean_line = "%d,mean,%.3f,%.3f,%.3f,%.3f,%.3f,%.3f\n" % (
            system_id,
            mean_p,
            mean_r,
            mean_rp,
            mean_ap,
            mean_nd10,
            mean_nd20,
        )
        f.write(mean_line)
        
       
            

    f.close()
    # --------------------------------------------------------
    # Run paired t-tests on per-query scores for selected system pairs
    run_ttests(all_p, all_r, all_rp, all_ap, all_ndcg10, all_ndcg20)



if __name__ == "__main__":
    evaluation_start()
