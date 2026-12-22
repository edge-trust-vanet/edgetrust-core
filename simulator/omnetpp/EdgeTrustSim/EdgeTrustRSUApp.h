#ifndef __EDGETRUSTRSUAPP_H_
#define __EDGETRUSTRSUAPP_H_

#include "veins/modules/application/ieee80211p/DemoBaseApplLayer.h"
#include "veins/modules/application/edgetrust/EdgeTrustSafetyMessage_m.h"
#include "veins/modules/application/edgetrust/LogisticRegressionPredictor.h"
#include "veins/modules/application/edgetrust/RandomForestPredictor.h"
#include <omnetpp/ccanvas.h>
#include "veins/base/phyLayer/PhyToMacControlInfo.h"
#include "veins/modules/phy/DeciderResult80211.h"
#include <map>
#include <set>
#include <vector>
#include <queue>
#include <fstream>
#include <mutex>
#include <string>

namespace veins {

// Forward declarations for Fog Layer & SDN Controller
struct FogMasterDigestEntry;
class EdgeTrustFogApp;
class EdgeTrustSDNController;
class EdgeTrustSDNPacket;

struct InterRSUDigestEntry {
    int nodeId = 0;
    double trustScore = 0.95;
    double historicalTrustScore = 0.95;
    double neighborTrustScoreAvg = 0.95;
    bool isMalicious = false;
    int attackType = 0;
    std::string verdict = "ACCEPT";
    std::string modelName = "RandomForest";
    int mlPrediction = 0;
    double mlConfidence = 0.0;
    Coord lastPos;
    double lastSpeed = 0.0;
    double packetDropRatio = 0.0;
    int falsePacketInjection = 0;
    int blackholeAttempts = 0;
    int sybilAttempts = 0;
    int denialOfService = 0;
    simtime_t lastSeen = SIMTIME_ZERO;
};

struct VehicleTelemetry {
    int nodeId = 0;
    Coord lastPos;
    double lastSpeed = 0.0;
    double lastDirection = 0.0;
    double lastAcceleration = 0.0;
    simtime_t lastTime = SIMTIME_ZERO;
    simtime_t firstSeen = SIMTIME_ZERO;

    int packetSent = 0;
    int packetReceived = 0;
    double packetDropRatio = 0.0;
    double lastLatency = 20.0;
    int retransmissionCount = 0;
    double signalStrength = -70.0;

    // Detailed Trust Evidence Factors
    double lastConsistency = 0.95;
    double lastPlausibility = 0.95;
    double lastCommScore = 0.95;
    double lastNeighborValidation = 0.95;
    double lastEvidenceScore = 0.95;

    // Dynamic Multi-Tier Trust Scores
    double trustScore = 0.95;
    double neighborTrustScoreAvg = 0.95;
    double historicalTrustScore = 0.95;

    // Detected Attack Indicators & Anomalies
    int falsePacketInjection = 0;
    int blackholeAttackAttempts = 0;
    int sybilAttackAttempts = 0;
    int denialOfService = 0;
    bool isMalicious = false;
    int attackType = 0;

    // Edge ML Classification State
    int lastMlPrediction = 0;
    double lastMlConfidence = 0.0;
    std::string lastVerdict = "ACCEPT";
    std::string lastModelName = "RandomForest";

    int totalEvaluations = 0;
    int bsmCountInLastSecond = 0;
    simtime_t secondWindowStart = SIMTIME_ZERO;
};

class VEINS_API EdgeTrustRSUApp : public DemoBaseApplLayer {
  public:
    EdgeTrustRSUApp() = default;
    virtual ~EdgeTrustRSUApp() override = default;

    // Public I2I inter-RSU communication interface
    virtual void receiveInterRSUTrustSync(int sourceRsuId, const std::vector<InterRSUDigestEntry>& digest);
    virtual void receiveInterRSUThreatAlert(int sourceRsuId, int offendingNodeId, int attackType, double confidence, const std::string& reason);

    // Public Fog layer interface
    virtual void receiveFogMasterDigest(const std::vector<FogMasterDigestEntry>& masterDigest);
    virtual void receiveFogRevocation(int offendingNodeId, int attackType, double confidence, const std::string& reason);

    // Public SDN Adaptive Forwarding Interface
    virtual void receiveSDNPacket(EdgeTrustSDNPacket* pkt);

  protected:
    virtual void initialize(int stage) override;
    virtual int numInitStages() const override { return 2; }
    virtual void onBSM(DemoSafetyMessage* bsm) override;
    virtual void handleSelfMsg(cMessage* msg) override;
    virtual void finish() override;

    virtual void broadcastSafetyAdvisory(int targetVehicleId, const std::string& verdict, double confidence);
    virtual void clearTransmissionArrows();
    virtual void addTransmissionArrow(const Coord& from, const Coord& to, const std::string& color);
    virtual Coord getModuleVisualPos(cModule* mod, const Coord& fallbackPos);

    // I2I communication handlers
    virtual void sendInterRSUTrustSync();
    virtual void sendInterRSUThreatAlert(int offendingNodeId, int attackType, double confidence, const std::string& reason);
    virtual void updateI2ICanvasVisual(const std::string& type, const std::string& color, const std::string& infoText);
    virtual void clearI2ICanvasVisual();

    // Fog Layer communication handlers
    virtual void reportToFog(const std::vector<InterRSUDigestEntry>& digest);
    virtual void reportThreatToFog(int offendingNodeId, int attackType, double confidence, const std::string& reason);

    // SDN Adaptive Forwarding Handlers
    virtual void sendSDNTransitPacket();
    virtual void forwardSDNPacket(EdgeTrustSDNPacket* pkt);
    virtual void processSDNQoSTransmission();
    virtual void reportLinkStatsToSDN(int neighborRsuId, double pdr, double latencyMs);

    virtual void logVehicleFeatures(int nodeId, double posX, double posY,
                                   double speed, double direction, double acceleration,
                                   int packetSent, int packetReceived, double dropRatio,
                                   double latency, int retxCount, double signalStrength,
                                   double trustScore, double neighborTrustAvg, double histTrust,
                                   int falseInjection, int blackholeAttempts, int sybilAttempts,
                                   int dosAttempts, int isMalicious);

    virtual void saveCheckpoint(const std::string& filepath);
    virtual bool loadCheckpoint(const std::string& filepath);

    int rsuId = 0;
    std::string mlModel = "random_forest"; // "random_forest" or "logistic_regression"
    std::string csvOutputPath;
    std::string mlDataCsvPath;
    double maxCommunicationRange = 85.0; // Realistic 802.11p RSU range (meters)

    // Checkpoint configuration
    bool saveCheckpointEnabled = true;
    bool loadCheckpointEnabled = false;
    std::string checkpointFilePath = "results/checkpoint_state.json";
    double checkpointInterval = 25.0; // seconds
    cMessage* checkpointTimerMsg = nullptr;

    // I2I edge backbone communication configuration
    bool enableInterRSU = true;
    double interRsuSyncInterval = 2.5; // seconds
    cMessage* interRsuSyncTimerMsg = nullptr;
    std::set<int> quarantinedNodes;
    int totalI2ISyncsSent = 0;
    int totalI2ISyncsReceived = 0;
    int totalI2IAlertsSent = 0;
    int totalI2IAlertsReceived = 0;

    // Fog Layer integration configuration & statistics
    bool enableFogIntegration = true;
    int fogId = 0;
    int defaultPeerRsuId = 1;
    int totalFogSyncsSent = 0;
    int totalFogMasterSyncsReceived = 0;
    int totalFogRevocationsReceived = 0;

    // SDN Adaptive Forwarding Configuration & Queues
    bool enableSDN = true;
    double sdnPacketInterval = 2.0;
    cMessage* sdnPacketTimerMsg = nullptr;
    int sdnPacketSequence = 0;
    std::queue<EdgeTrustSDNPacket*> sdnHighPriorityQueue;   // Class 0: Safety Critical
    std::queue<EdgeTrustSDNPacket*> sdnNormalPriorityQueue; // Class 1: Trust/Control
    std::queue<EdgeTrustSDNPacket*> sdnBestEffortQueue;    // Class 2: Telemetry/Best-Effort

    // Fault injection
    double nodeFailTime = -1.0;
    bool isNodeCrashed = false;
    cMessage* nodeCrashTimerMsg = nullptr;

    int totalSDNPacketsOriginated = 0;
    int totalSDNPacketsForwarded = 0;
    int totalSDNPacketsDelivered = 0;
    int totalSDNDetoursExecuted = 0;
    int totalSDNPacketsDropped = 0;

    std::map<int, VehicleTelemetry> vehicleRecords;

    // Per-message observation log (features computed only from received messages;
    // the attack type is copied from the message for offline evaluation only).
    struct ObservedStream {
        int count = 0;
        simtime_t first;
        simtime_t lastTime;
        Coord lastPos;
        double lastSpeed = 0.0;
    };
    std::map<int, ObservedStream> observedStreams;
    static std::ofstream observedLog;
    static std::string observedLogPath;
    void openObservedLog();
    void logObservedMessage(DemoSafetyMessage* bsm, int senderId, int seqNo, int groundTruthAttack, const Coord& pos);

    static std::mutex csvFileMutex;
    static bool headerWritten;
    static int totalExtractedRecords;
};

} // namespace veins

#endif // __EDGETRUSTRSUAPP_H_
