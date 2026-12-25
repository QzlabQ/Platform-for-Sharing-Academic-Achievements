package org.scholarflow.processing.api;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatIllegalArgumentException;

import java.math.BigDecimal;
import java.net.URI;
import java.text.Normalizer;
import java.time.Instant;
import java.util.ArrayList;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.scholarflow.common.api.ObjectReference;

class ProcessingContractTest {
    @Test
    void examplesCoverAllFourAchievementTypesAndKeepTraceability() {
        List<ProcessingExamples.Example> examples =
                List.of(
                        ProcessingExamples.paper(),
                        ProcessingExamples.patent(),
                        ProcessingExamples.project(),
                        ProcessingExamples.award());

        assertThat(examples)
                .extracting(ProcessingExamples.Example::type)
                .containsExactly(
                        AchievementType.PAPER,
                        AchievementType.PATENT,
                        AchievementType.PROJECT,
                        AchievementType.AWARD);
        for (ProcessingExamples.Example example : examples) {
            assertThat(example.normalizedRecord().type()).isEqualTo(example.type());
            assertThat(example.result().status()).isEqualTo(ProcessingResult.Status.ACCEPTED);
            assertThat(example.result().normalizedRecord()).isSameAs(example.normalizedRecord());
            assertThat(example.batch().rows()).hasSize(1);
            assertThat(example.result().location().taskId()).isEqualTo(example.batch().taskId());
            assertThat(example.result().location().batchId()).isEqualTo(example.batch().batchId());
            assertThat(example.result().location().rowNo())
                    .isEqualTo(example.batch().rows().getFirst().rowNo());
            assertThat(example.result().rawRecordRef().area())
                    .isEqualTo(ObjectReference.Area.SOURCE);
        }
    }

    @Test
    void publicCollectionsCannotBeChangedAfterConstruction() {
        ProcessingExamples.Example paper = ProcessingExamples.paper();

        assertThat(paper.batch().rows()).isUnmodifiable();
        assertThat(paper.normalizedRecord().authors()).isUnmodifiable();
        assertThat(paper.normalizedRecord().identifiers()).isUnmodifiable();
        assertThat(ProcessingExamples.workCandidate().featureScores()).isUnmodifiable();
    }

    @Test
    void resultRequiresRecordForContinuationAndErrorForRejection() {
        ProcessingExamples.Example paper = ProcessingExamples.paper();
        ProcessingResult.Location location = paper.result().location();

        assertThatIllegalArgumentException()
                .isThrownBy(
                        () ->
                                new ProcessingResult(
                                        location,
                                        ProcessingResult.Status.ACCEPTED,
                                        null,
                                        List.of(),
                                        List.of(),
                                        paper.result().rawRecordRef(),
                                        "clean-v1"));
        assertThatIllegalArgumentException()
                .isThrownBy(
                        () ->
                                new ProcessingResult(
                                        location,
                                        ProcessingResult.Status.REJECTED,
                                        null,
                                        List.of(),
                                        List.of(),
                                        paper.result().rawRecordRef(),
                                        "clean-v1"));

        ProcessingResult rejected =
                new ProcessingResult(
                        location,
                        ProcessingResult.Status.REJECTED,
                        null,
                        List.of(),
                        List.of(new ProcessingResult.Issue("SCHEMA_INVALID", "标题缺失")),
                        paper.result().rawRecordRef(),
                        "clean-v1");
        assertThat(rejected.normalizedRecord()).isNull();
        assertThat(rejected.errors()).hasSize(1);

        ProcessingResult held =
                new ProcessingResult(
                        location,
                        ProcessingResult.Status.HELD,
                        null,
                        List.of(new ProcessingResult.Issue("UNKNOWN_TYPE", "成果类型未知")),
                        List.of(),
                        paper.result().rawRecordRef(),
                        "clean-v1");
        assertThat(held.normalizedRecord()).isNull();
        assertThat(held.warnings()).hasSize(1);
    }

    @Test
    void matchCandidateRequiresAllDocumentedFeaturesAndCopiesThem() {
        MatchCandidate work = ProcessingExamples.workCandidate();
        MatchCandidate scholar = ProcessingExamples.scholarCandidate();

        assertThat(work.featureScores()).hasSize(5);
        assertThat(scholar.featureScores()).hasSize(5);
        assertThat(work.decision()).isEqualTo(MatchCandidate.Decision.PENDING);
        assertThat(work.score().orElseThrow()).isEqualByComparingTo("0.61375");
        assertThat(work.evidenceLevel()).isEqualTo(MatchCandidate.EvidenceLevel.INDEPENDENT);

        EnumMap<MatchCandidate.Feature, BigDecimal> incomplete =
                new EnumMap<>(MatchCandidate.Feature.class);
        incomplete.put(MatchCandidate.Feature.TITLE, BigDecimal.ONE);
        assertThatIllegalArgumentException()
                .isThrownBy(
                        () ->
                                new MatchCandidate(
                                        UUID.randomUUID(),
                                        MatchCandidate.EntityType.ACHIEVEMENT,
                                        UUID.randomUUID(),
                                        UUID.randomUUID(),
                                        incomplete,
                                        Optional.empty(),
                                        MatchCandidate.EvidenceLevel.LOW_CONFIDENCE,
                                        "evidence",
                                        "match-v1",
                                        MatchCandidate.Decision.PENDING));
    }

    @Test
    void candidateScoresMustBeInTheUnitInterval() {
        Map<MatchCandidate.Feature, BigDecimal> invalid =
                new EnumMap<>(ProcessingExamples.workCandidate().featureScores());
        invalid.put(MatchCandidate.Feature.TITLE, new BigDecimal("1.01"));

        assertThatIllegalArgumentException()
                .isThrownBy(
                        () ->
                                new MatchCandidate(
                                        UUID.randomUUID(),
                                        MatchCandidate.EntityType.ACHIEVEMENT,
                                        UUID.randomUUID(),
                                        UUID.randomUUID(),
                                        invalid,
                                        Optional.of(BigDecimal.ONE),
                                        MatchCandidate.EvidenceLevel.HIGH,
                                        "evidence",
                                        "match-v1",
                                        MatchCandidate.Decision.PENDING));
    }

    @Test
    void batchUsesSourceObjectsAndAtMostOneHundredRows() {
        ProcessingExamples.Example paper = ProcessingExamples.paper();
        ProcessingBatch.Row template = paper.batch().rows().getFirst();
        ObjectReference proof =
                new ObjectReference(ObjectReference.Area.PROOF, "proof/private.pdf");

        assertThatIllegalArgumentException()
                .isThrownBy(
                        () ->
                                new ProcessingBatch(
                                        UUID.randomUUID(),
                                        UUID.randomUUID(),
                                        "clean-v1",
                                        List.of(
                                                new ProcessingBatch.Row(
                                                        1, proof, template.source()))));

        List<ProcessingBatch.Row> rows = new ArrayList<>();
        for (int rowNo = 1; rowNo <= 101; rowNo++) {
            rows.add(
                    new ProcessingBatch.Row(
                            rowNo,
                            new ObjectReference(
                                    ObjectReference.Area.SOURCE, "batch/row-" + rowNo + ".json"),
                            template.source()));
        }
        assertThatIllegalArgumentException()
                .isThrownBy(
                        () ->
                                new ProcessingBatch(
                                        UUID.randomUUID(), UUID.randomUUID(), "clean-v1", rows));
    }

    @Test
    void sourceRequiresAUsableHttpAddress() {
        assertThatIllegalArgumentException()
                .isThrownBy(
                        () ->
                                new SourceMetadata(
                                        "模拟来源",
                                        URI.create("file:///private/input.xml"),
                                        Instant.EPOCH,
                                        "虚构许可",
                                        Optional.empty()));
    }

    @Test
    void normalizedTitleMayExpandBeyondDisplayTitleLimit() {
        ProcessingExamples.Example paper = ProcessingExamples.paper();
        NormalizedRecord original = paper.normalizedRecord();
        String displayTitle = "\uFB03".repeat(300);
        String normalizedTitle = Normalizer.normalize(displayTitle, Normalizer.Form.NFKC);
        assertThat(displayTitle.codePointCount(0, displayTitle.length())).isEqualTo(300);
        assertThat(normalizedTitle.codePointCount(0, normalizedTitle.length())).isEqualTo(900);

        NormalizedRecord expanded =
                new NormalizedRecord(
                        original.recordId(),
                        original.type(),
                        displayTitle,
                        normalizedTitle,
                        original.year(),
                        original.identifiers(),
                        original.authors(),
                        original.institutions(),
                        original.domains(),
                        original.source(),
                        original.recordVersion());

        assertThat(expanded.title()).isEqualTo(displayTitle);
        assertThat(expanded.titleNormalized()).hasSize(900);
        assertThatIllegalArgumentException()
                .isThrownBy(
                        () ->
                                new NormalizedRecord(
                                        original.recordId(),
                                        original.type(),
                                        displayTitle,
                                        " ",
                                        original.year(),
                                        original.identifiers(),
                                        original.authors(),
                                        original.institutions(),
                                        original.domains(),
                                        original.source(),
                                        original.recordVersion()));
    }
}
