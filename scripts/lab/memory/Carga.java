import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * Ocupa memória de propósito, para comparar configurações da JVM dentro do mesmo limite de container.
 * Uso: Carga (MiB no heap) (MiB fora do heap)
 */
public final class Carga {

    private static final int MIB = 1 << 20;

    private Carga() {
    }

    public static void main(String[] args) {
        int heap = Integer.parseInt(args[0]);
        int direct = Integer.parseInt(args[1]);
        System.out.println("heap máximo: " + Runtime.getRuntime().maxMemory() / MIB + " MiB");

        List<byte[]> kept = new ArrayList<>();
        for (int i = 0; i < heap; i++) {
            byte[] block = new byte[MIB];
            // escrever em todo o bloco faz o sistema reservar a memória de verdade
            Arrays.fill(block, (byte) 1);
            kept.add(block);
        }
        ByteBuffer buffer = ByteBuffer.allocateDirect(direct * MIB);
        while (buffer.hasRemaining()) {
            buffer.put((byte) 1);
        }
        System.out.println("terminou com " + kept.size() + " MiB no heap e " + buffer.capacity() / MIB + " MiB fora dele");
    }
}
