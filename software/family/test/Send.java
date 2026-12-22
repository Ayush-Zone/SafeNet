package in.bitmesra.safenet;

// Desktop-only fixture. Exercises the same transport compiled into the APK.
import java.io.BufferedReader;
import java.io.InputStreamReader;
public final class Send {
    public static void main(String[] args) throws Exception {
        if (PhoneClient.privateHost("127.0.0.1") || PhoneClient.privateHost("8.8.8.8") ||
            PhoneClient.privateHost("10.0.0.999") || !PhoneClient.privateHost("192.168.15.3"))
            throw new AssertionError("Incorrect LAN address validation");
        BufferedReader input = new BufferedReader(new InputStreamReader(System.in));
        PhoneClient phone = new PhoneClient("127.0.0.1", input.readLine());
        if (args.length > 0 && args[0].equals("drill")) {
            phone.control("practice", System.currentTimeMillis(), 0);
            System.out.println("practice");
            long stamp = 0;
            String command;
            while ((command = input.readLine()) != null) {
                if (command.equals("stop")) {
                    phone.send("stop", 0, 0, 0, 0);
                    System.out.println("stopped");
                    return;
                }
                if (command.equals("sos")) stamp = System.currentTimeMillis();
                if (command.equals("sos") || command.equals("check")) {
                    System.out.println(phone.control(command, stamp, 0));
                } else {
                    System.out.println(phone.control("distance", System.currentTimeMillis(), Integer.parseInt(command)));
                }
            }
            return;
        }
        phone.send("hello", 0, 0, 0, 0);
        if (!phone.supportsDrills()) throw new AssertionError("Missing drill support");
        long event = System.currentTimeMillis();
        if (phone.control("sos", event, 0) != 1) throw new AssertionError("No SOS receipt");
        System.out.println("sos-before-fix");
        input.readLine();
        if (phone.control("check", event, 0) != 2) throw new AssertionError("No dashboard acknowledgement");
        phone.send("fix", 23.41778, 85.44199, 9, System.currentTimeMillis());
        System.out.println("paired");
        input.readLine();
        phone.send("fix", 23.45, 85.44, 8, System.currentTimeMillis());
        System.out.println("moved");
        input.readLine();
        phone.send("stop", 0, 0, 0, 0);
        System.out.println("stopped");
    }
}
