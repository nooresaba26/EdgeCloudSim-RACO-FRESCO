package edu.boun.edgecloudsim.applications.tutorial3;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.StringJoiner;
import org.cloudbus.cloudsim.Vm;

/** One independent edge-only task. Exact enumeration of the finite constrained argmin. */
final class FrescoPolicy {
    private record Option(RacoServer server, double reputation, double verifiedTime,
            double response, double energy, double price) {}

    private static final int K = Integer.getInteger("fresco.k", 5);
    static final boolean REQUIRE_CORRECT = Boolean.getBoolean("fresco.requireCorrect");
    private static final boolean FALLBACK = Boolean.getBoolean("fresco.fallback");
    private static final double INITIAL_ENERGY = 1000; // joules per mobile device
    // Eq. 9–10 rates in currency/(MI*s), currency/(MB*s), and currency/s.
    // The thesis datacenter is free. Other tariffs must be supplied in these units.
    private static final double CPU_RATE = rate("fresco.cpuRate");
    private static final double STORAGE_RATE = rate("fresco.storageRate");
    private static final double EDGE_RATE = rate("fresco.edgeRate");
    private final Map<Integer, Double> battery = new HashMap<>();
    private final List<Option> options = new ArrayList<>();
    private double threshold;

    private static double rate(String name) {
        double value = Double.parseDouble(System.getProperty(name, "0"));
        if (!Double.isFinite(value) || value < 0) throw new IllegalArgumentException(name);
        return value;
    }

    void begin(RacoTask task, List<RacoServer> servers, double now) {
        if (K < 1) throw new IllegalArgumentException("fresco.k must be positive");
        options.clear();
        List<Double> reputations = new ArrayList<>();
        StringJoiner pool = new StringJoiner("|");
        for (RacoServer server : servers) {
            double r = server.reputation(now);
            reputations.add(r);
            pool.add(server.id + ":" + r);
        }
        reputations.sort(Comparator.reverseOrder());
        threshold = reputations.get(Math.min(K, reputations.size()) - 1);
        task.frescoPool = pool.toString();
        task.frescoBattery = battery.getOrDefault(task.getMobileDeviceId(), INITIAL_ENERGY);
    }

    void consider(RacoServer server, RacoTask task, double now, double predicted,
            double up, double down) {
        double response = predicted - RacoRules.VERIFY;
        double remoteTime = response - up - down; // FIFO wait + service
        double energy = 1.3 * up + 0.3 * remoteTime + down;
        double dataMb = RacoServer.storageMb(task);
        double price = remoteTime * (CPU_RATE * task.getCloudletLength()
                + STORAGE_RATE * dataMb + EDGE_RATE);
        if (energy >= task.frescoBattery || dataMb > server.freeStorageMb()) return;
        options.add(new Option(server, server.reputation(now), predicted, response, energy, price));
    }

    Vm finish(RacoTask task, double up, int physicallyFeasible) {
        if (options.isEmpty()) {
            task.refusal = physicallyFeasible == 0 ? "NO_FEASIBLE" : "FRESCO_RESOURCE";
            return null;
        }
        double minRt = options.stream().mapToDouble(Option::response).min().orElseThrow();
        double minEc = options.stream().mapToDouble(Option::energy).min().orElseThrow();
        double minPr = options.stream().mapToDouble(Option::price).min().orElseThrow();
        Option best = null, bestPhysical = null;
        double bestScore = Double.POSITIVE_INFINITY, bestPhysicalScore = Double.POSITIVE_INFINITY;
        StringJoiner audit = new StringJoiner("|");
        for (Option c : options) {
            double score = 0.5 * (c.response - minRt) + 0.4 * (c.energy - minEc)
                    + 0.1 * (c.price - minPr);
            audit.add(c.server.id + ":" + c.response + ":" + c.energy + ":" + c.price);
            if (score < bestPhysicalScore) {
                bestPhysical = c;
                bestPhysicalScore = score;
            }
            if (c.reputation < threshold) continue;
            if (c.server.id == 1) task.h1Admissible = true;
            if (score < bestScore) {
                best = c;
                bestScore = score;
            }
        }
        task.frescoCandidates = audit.toString();
        if (best == null && FALLBACK) {
            best = bestPhysical;
            task.frescoChoice = "fallback";
        } else if (best != null) {
            task.frescoChoice = "ranked";
        }
        if (best == null) {
            task.refusal = "REP_FILTER";
            return null;
        }
        task.server = best.server;
        task.predicted = best.verifiedTime;
        task.uploadSeconds = up;
        task.reputationBefore = best.reputation;
        task.unresolvedBefore = best.server.unresolved();
        battery.put(task.getMobileDeviceId(), task.frescoBattery - best.energy);
        return best.server.vm;
    }
}
