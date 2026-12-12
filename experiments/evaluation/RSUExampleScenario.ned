import org.car2x.veins.nodes.RSU;
import org.car2x.veins.nodes.Scenario;
import org.car2x.veins.modules.application.edgetrust.EdgeTrustFogApp;
import org.car2x.veins.modules.application.edgetrust.EdgeTrustSDNController;

network RSUExampleScenario extends Scenario
{
    submodules:
        rsu[4]: RSU {
            @display("p=150,140;i=veins/sign/yellowdiamond;is=vs");
        }
        fog[2]: EdgeTrustFogApp {
            @display("p=118,15;i=device/server;is=s");
        }
        sdn: EdgeTrustSDNController {
            @display("p=118,8;i=device/server2;is=s");
        }
}
