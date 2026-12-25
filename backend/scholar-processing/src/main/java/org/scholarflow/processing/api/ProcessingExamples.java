package org.scholarflow.processing.api;

import java.math.BigDecimal;
import java.net.URI;
import java.time.Instant;
import java.util.EnumMap;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import java.util.UUID;
import org.scholarflow.common.api.ObjectReference;

/** 四类成果的公开示例，供采集适配测试和模块联调复用。 */
public final class ProcessingExamples {
    private static final Instant COLLECTED_AT = Instant.parse("2026-12-24T00:00:00Z");
    private static final String RULE_VERSION = "clean-v1";

    private ProcessingExamples() {}

    public static Example paper() {
        return example(
                1,
                AchievementType.PAPER,
                "面向成果检索的评测方法研究",
                2025,
                new NormalizedRecord.Identifier(
                        NormalizedRecord.IdentifierKind.DOI,
                        "doi",
                        "10.99999/example.paper",
                        Optional.of("10.99999/example.paper")),
                List.of("模拟林甲", "模拟周乙"));
    }

    public static Example patent() {
        return example(
                2,
                AchievementType.PATENT,
                "一种用于成果检索的数据处理装置",
                2025,
                new NormalizedRecord.Identifier(
                        NormalizedRecord.IdentifierKind.PATENT_APPLICATION,
                        "CN",
                        "SIM-CN-0001",
                        Optional.of("sim-cn-0001")),
                List.of("模拟林甲", "模拟周乙"));
    }

    public static Example project() {
        return example(
                3,
                AchievementType.PROJECT,
                "模拟科研成果管理平台建设",
                2024,
                new NormalizedRecord.Identifier(
                        NormalizedRecord.IdentifierKind.PROJECT_APPROVAL,
                        "模拟科研基金",
                        "SIM-P-0001",
                        Optional.of("sim-p-0001")),
                List.of("模拟林甲"));
    }

    public static Example award() {
        return example(
                4,
                AchievementType.AWARD,
                "模拟科技成果一等奖",
                2025,
                new NormalizedRecord.Identifier(
                        NormalizedRecord.IdentifierKind.AWARD,
                        "模拟计算机学会/2025",
                        "SIM-A-0001",
                        Optional.of("sim-a-0001")),
                List.of("模拟林甲", "模拟周乙"));
    }

    /** 一个普通成果候选，特征分数覆盖文档规定的五项。 */
    public static MatchCandidate workCandidate() {
        EnumMap<MatchCandidate.Feature, BigDecimal> scores =
                new EnumMap<>(MatchCandidate.Feature.class);
        scores.put(MatchCandidate.Feature.TITLE, new BigDecimal("0.475"));
        scores.put(MatchCandidate.Feature.YEAR, BigDecimal.ONE);
        scores.put(MatchCandidate.Feature.AUTHORS, BigDecimal.ONE);
        scores.put(MatchCandidate.Feature.VENUE_OR_INSTITUTION, BigDecimal.ZERO);
        scores.put(MatchCandidate.Feature.SOURCE_CONSISTENCY, BigDecimal.ZERO);
        return new MatchCandidate(
                uuid(501),
                MatchCandidate.EntityType.ACHIEVEMENT,
                uuid(601),
                uuid(602),
                scores,
                Optional.of(new BigDecimal("0.61375")),
                MatchCandidate.EvidenceLevel.INDEPENDENT,
                "examples/candidates/achievement-1",
                "match-v1",
                MatchCandidate.Decision.PENDING);
    }

    /** 一个署名人选候选，展示缺失 ORCID 时的特征表示。 */
    public static MatchCandidate scholarCandidate() {
        EnumMap<MatchCandidate.Feature, BigDecimal> scores =
                new EnumMap<>(MatchCandidate.Feature.class);
        scores.put(MatchCandidate.Feature.NAME, BigDecimal.ONE);
        scores.put(MatchCandidate.Feature.INSTITUTION, BigDecimal.ONE);
        scores.put(MatchCandidate.Feature.ORCID, BigDecimal.ZERO);
        scores.put(MatchCandidate.Feature.COAUTHOR, new BigDecimal("0.5"));
        scores.put(MatchCandidate.Feature.DOMAIN, BigDecimal.ONE);
        return new MatchCandidate(
                uuid(502),
                MatchCandidate.EntityType.CONTRIBUTION_SCHOLAR,
                uuid(603),
                uuid(604),
                scores,
                Optional.of(new BigDecimal("0.75")),
                MatchCandidate.EvidenceLevel.REVIEW,
                "examples/candidates/scholar-1",
                "match-v1",
                MatchCandidate.Decision.PENDING);
    }

    private static Example example(
            int index,
            AchievementType type,
            String title,
            int year,
            NormalizedRecord.Identifier identifier,
            List<String> authorNames) {
        UUID taskId = uuid(100 + index);
        UUID batchId = uuid(200 + index);
        UUID recordId = uuid(300 + index);
        String category = type.value();
        ObjectReference rawRef =
                new ObjectReference(
                        ObjectReference.Area.SOURCE,
                        "examples/" + category + "-" + index + ".json");
        SourceMetadata source =
                new SourceMetadata(
                        "模拟" + category + "目录",
                        URI.create("https://data.invalid/examples/" + category + "/" + index),
                        COLLECTED_AT,
                        "虚构资料，仅用于本地开发与测试",
                        Optional.of("EXAMPLE-" + category + "-" + index));
        ProcessingBatch batch =
                new ProcessingBatch(
                        taskId,
                        batchId,
                        RULE_VERSION,
                        List.of(new ProcessingBatch.Row(1, rawRef, source)));
        List<NormalizedRecord.Author> authors =
                authorNames.stream()
                        .map(
                                name ->
                                        new NormalizedRecord.Author(
                                                name,
                                                name,
                                                Optional.empty(),
                                                List.of("模拟青岚大学", "模拟云川研究院")))
                        .toList();
        NormalizedRecord record =
                new NormalizedRecord(
                        recordId,
                        type,
                        title,
                        title,
                        year,
                        List.of(identifier),
                        authors,
                        List.of(
                                new NormalizedRecord.Institution(
                                        "模拟青岚大学",
                                        "模拟青岚大学",
                                        Optional.of("SIM-ORG-1"),
                                        Optional.of("CN")),
                                new NormalizedRecord.Institution(
                                        "模拟云川研究院",
                                        "模拟云川研究院",
                                        Optional.of("SIM-ORG-2"),
                                        Optional.of("CN"))),
                        List.of(
                                new NormalizedRecord.Domain(
                                        "计算机科学",
                                        Optional.of("数据管理"),
                                        "模拟目录",
                                        Optional.of(new BigDecimal("0.9")))),
                        source,
                        0);
        ProcessingResult result =
                new ProcessingResult(
                        new ProcessingResult.Location(taskId, batchId, 1),
                        ProcessingResult.Status.ACCEPTED,
                        record,
                        List.of(),
                        List.of(),
                        rawRef,
                        RULE_VERSION);
        return new Example(type, batch, record, result);
    }

    private static UUID uuid(int value) {
        return UUID.fromString("00000000-0000-4000-8000-%012x".formatted(value));
    }

    public record Example(
            AchievementType type,
            ProcessingBatch batch,
            NormalizedRecord normalizedRecord,
            ProcessingResult result) {
        public Example {
            Objects.requireNonNull(type, "type");
            Objects.requireNonNull(batch, "batch");
            Objects.requireNonNull(normalizedRecord, "normalizedRecord");
            Objects.requireNonNull(result, "result");
            if (normalizedRecord.type() != type
                    || result.status() != ProcessingResult.Status.ACCEPTED
                    || result.normalizedRecord() != normalizedRecord
                    || batch.rows().size() != 1
                    || !result.location().taskId().equals(batch.taskId())
                    || !result.location().batchId().equals(batch.batchId())
                    || result.location().rowNo() != batch.rows().getFirst().rowNo()) {
                throw new IllegalArgumentException("example batch, record and result must match");
            }
        }
    }
}
