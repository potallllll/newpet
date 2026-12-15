package com.newpet.service.aireport;

import static com.newpet.service.aireport.WashReportState.*;
import static java.nio.file.StandardOpenOption.*;

import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.*;

/** Single-host synthetic store. Neither Spring nor a production provider may instantiate this class. */
final class OfflineWashReportJournal {
    private static final int FORMAT = 1, DIGEST = 32, MAX_BYTES = 8 * 1024 * 1024;
    private static final Object JVM_LOCK = new Object();
    private static final ObjectMapper JSON = new ObjectMapper().registerModule(new JavaTimeModule())
            .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS)
            .enable(JsonParser.Feature.STRICT_DUPLICATE_DETECTION);
    private final Path directory, data, lock;

    record Action(UUID customerActionId, UUID requestId) {
        Action { Objects.requireNonNull(customerActionId); Objects.requireNonNull(requestId); }
    }
    record Entry(WashReportState state, List<Action> actions, UUID syntheticDebitRequest) {
        Entry {
            Objects.requireNonNull(state);
            actions = List.copyOf(actions);
            Attempt a = state.attempt();
            if (actions.size() != a.number() || !actions.getLast().equals(new Action(a.customerActionId(), a.requestId()))
                    || !Objects.equals(syntheticDebitRequest, state.phase() == Phase.READY ? a.requestId() : null))
                throw new IllegalArgumentException("Inconsistent attempt, history or synthetic debit");
        }
    }
    record Snapshot(int version, Map<String, Entry> orders) {
        Snapshot {
            if (version != FORMAT) throw new IllegalArgumentException("Unsupported journal version");
            orders = Map.copyOf(orders);
            Set<UUID> actions = new HashSet<>(), requests = new HashSet<>();
            Set<String> grants = new HashSet<>();
            for (var row : orders.entrySet()) {
                var entry = row.getValue();
                var a = entry.state().attempt();
                if (!row.getKey().equals(a.subject().orderId()) || !grants.add(a.grant().ledgerGrantRef()))
                    throw new IllegalArgumentException("Invalid synthetic order or duplicate grant");
                for (var action : entry.actions())
                    if (!actions.add(action.customerActionId()) || !requests.add(action.requestId()))
                        throw new IllegalArgumentException("Duplicate original action or request");
            }
        }
    }
    record Change<T>(Snapshot next, T result) {}
    interface Edit<T> { Change<T> apply(Snapshot current) throws IOException; }

    private OfflineWashReportJournal(Path dir) {
        directory = dir;
        data = dir.resolve("reports.bin");
        lock = dir.resolve("reports.lock");
    }
    /** Refuses to initialize any existing directory, including an incomplete or damaged one. */
    static OfflineWashReportJournal createFresh(Path path) throws IOException {
        Path dir = Files.createDirectory(path).toRealPath();
        var journal = new OfflineWashReportJournal(dir);
        Files.createFile(journal.lock);
        journal.exclusive(() -> { journal.write(new Snapshot(FORMAT, Map.of())); return null; });
        return journal;
    }
    static OfflineWashReportJournal reopen(Path path) throws IOException {
        var journal = new OfflineWashReportJournal(path.toRealPath());
        journal.transact(snapshot -> new Change<>(null, null)); // validate; never re-bootstrap missing state
        return journal;
    }
    <T> T transact(Edit<T> edit) throws IOException {
        return exclusive(() -> {
            var change = edit.apply(read());
            if (change.next() != null) write(change.next());
            return change.result(); // an effect is not observable if publication threw
        });
    }
    private interface Operation<T> { T run() throws IOException; }
    private <T> T exclusive(Operation<T> op) throws IOException {
        // FileLock serializes cooperating processes; the monitor avoids overlapping locks across local instances.
        synchronized (JVM_LOCK) {
            try (var file = FileChannel.open(lock, WRITE, LinkOption.NOFOLLOW_LINKS);
                 var held = file.lock()) {
                return op.run();
            }
        }
    }
    private Snapshot read() throws IOException {
        try (var file = FileChannel.open(data, READ, LinkOption.NOFOLLOW_LINKS)) {
            long size = file.size();
            if (size <= DIGEST || size > MAX_BYTES + DIGEST) throw new IOException("Invalid journal size");
            ByteBuffer bytes = ByteBuffer.allocate((int) size);
            while (bytes.hasRemaining()) if (file.read(bytes) < 0) throw new IOException("Truncated journal");
            byte[] all = bytes.array(), body = Arrays.copyOfRange(all, DIGEST, all.length);
            if (!MessageDigest.isEqual(Arrays.copyOf(all, DIGEST), hash(body))) throw new IOException("Journal checksum mismatch");
            return JSON.readValue(body, Snapshot.class);
        }
    }
    private void write(Snapshot next) throws IOException {
        byte[] body = JSON.writeValueAsBytes(next);
        if (body.length > MAX_BYTES) throw new IOException("Isolated journal capacity exceeded");
        Path temp = Files.createTempFile(directory, "candidate-", ".tmp");
        try {
            try (var channel = FileChannel.open(temp, WRITE)) {
                for (byte[] part : List.of(hash(body), body)) {
                    ByteBuffer bytes = ByteBuffer.wrap(part);
                    while (bytes.hasRemaining()) channel.write(bytes);
                }
                channel.force(true);
            }
            // Do not fall back to a non-atomic copy; an orphan temp is never considered committed.
            Files.move(temp, data, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        } finally {
            Files.deleteIfExists(temp);
        }
    }
    private static byte[] hash(byte[] input) {
        try { return MessageDigest.getInstance("SHA-256").digest(input); }
        catch (NoSuchAlgorithmException impossible) { throw new IllegalStateException(impossible); }
    }
}
