package org.scholarflow.processing.infrastructure;

import java.net.URI;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDate;
import java.util.Arrays;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import org.scholarflow.processing.api.AchievementType;
import org.scholarflow.processing.api.NormalizedRecord;
import org.scholarflow.processing.api.NormalizedRecord.Author;
import org.scholarflow.processing.api.NormalizedRecord.Identifier;
import org.scholarflow.processing.api.NormalizedRecord.Institution;
import org.scholarflow.processing.api.RecordMatcher.Affiliation;
import org.scholarflow.processing.api.RecordMatcher.Person;
import org.scholarflow.processing.api.RecordMatcher.Venue;
import org.scholarflow.processing.api.RecordMatcher.Work;
import org.scholarflow.processing.api.SourceMetadata;
import org.scholarflow.processing.cleaning.Normalization;
import org.scholarflow.processing.matching.MatchingService;
import org.scholarflow.processing.matching.WorkNumber;
import org.springframework.jdbc.core.simple.JdbcClient;

/** 先从正式库选出可能匹配的记录。强标识不受年份和题名限制，排序及阈值由匹配服务判断。 */
final class JdbcMatchPool {
    private final JdbcClient jdbc;

    JdbcMatchPool(JdbcClient jdbc) {
        this.jdbc = jdbc;
    }

    List<Work> works(Work input, WorkNumber number) {
        var r = input.record();
        String[] numbers = number.comparisonNumbers().toArray(String[]::new);
        var patterns =
                MatchingService.titlePairs(r.titleNormalized()).stream()
                        .map(
                                pair ->
                                        "%"
                                                + pair.replace("\\", "\\\\")
                                                        .replace("%", "\\%")
                                                        .replace("_", "\\_")
                                                + "%")
                        .toArray(String[]::new);
        return jdbc.sql(
                        """
                SELECT a.id,a.record_version,a.title,a.title_normalized,a.year,a.primary_source_id,
                       s.source_name,r.source_url,r.collected_at,r.license_note,r.source_record_id,
                       p.venue,coalesce(p.doi,t.application_no,j.approval_no,w.award_no) AS number,
                       coalesce(t.country_code,j.funder,concat_ws('/',w.issuer,w.award_year)) AS scope,
                       ARRAY(SELECT c.raw_name FROM contribution c WHERE c.achievement_id=a.id
                             ORDER BY c.position_no,c.id) AS names,
                       ARRAY(SELECT DISTINCT i.name FROM contribution c
                             JOIN contribution_institution ci ON ci.contribution_id=c.id
                             JOIN institution i ON i.id=ci.institution_id
                             WHERE c.achievement_id=a.id) AS institutions
                  FROM achievement a JOIN source_record r ON r.id=a.primary_source_id
                  JOIN data_source s ON s.id=r.source_id
                  LEFT JOIN paper p ON p.achievement_id=a.id
                  LEFT JOIN patent t ON t.achievement_id=a.id
                  LEFT JOIN research_project j ON j.achievement_id=a.id
                  LEFT JOIN award w ON w.achievement_id=a.id
                 WHERE a.type=? AND a.id<>? AND (
                    lower(coalesce(p.doi,t.application_no,j.approval_no,w.award_no))=ANY(?)
                    OR ((?::int IS NULL OR a.year IS NULL OR abs(a.year-?)<=1)
                        AND a.title_normalized LIKE ANY(?)))
                """)
                .params(r.type().value(), input.id(), numbers, r.year(), r.year(), patterns)
                .query((rs, n) -> work(rs, r.type()))
                .list();
    }

    private Work work(ResultSet rs, AchievementType type) throws SQLException {
        var source =
                new SourceMetadata(
                        rs.getString("source_name"),
                        URI.create(rs.getString("source_url")),
                        rs.getTimestamp("collected_at").toInstant(),
                        rs.getString("license_note"),
                        Optional.ofNullable(rs.getString("source_record_id")));
        var authors =
                Arrays.stream((String[]) rs.getArray("names").getArray())
                        .map(name -> author(name, null))
                        .toList();
        var institutions =
                Arrays.stream((String[]) rs.getArray("institutions").getArray())
                        .map(
                                name ->
                                        new Institution(
                                                name,
                                                Normalization.comparison(name),
                                                Optional.empty(),
                                                Optional.empty()))
                        .toList();
        String scope = type == AchievementType.PAPER ? "doi" : rs.getString("scope");
        var ids =
                Optional.ofNullable(rs.getString("number")).stream()
                        .map(
                                number ->
                                        new Identifier(
                                                WorkNumber.kind(type),
                                                scope,
                                                number,
                                                Optional.of(Normalization.comparison(number))))
                        .toList();
        var record =
                new NormalizedRecord(
                        rs.getObject("primary_source_id", UUID.class),
                        type,
                        rs.getString("title"),
                        rs.getString("title_normalized"),
                        rs.getObject("year", Integer.class),
                        ids,
                        authors,
                        institutions,
                        List.of(),
                        source,
                        rs.getLong("record_version"));
        return new Work(
                rs.getObject("id", UUID.class),
                record,
                Optional.ofNullable(rs.getString("venue"))
                        .filter(v -> !v.isBlank())
                        .map(v -> new Venue(Normalization.comparison(v), Optional.empty())));
    }

    List<Person> scholars(Author byline) {
        return jdbc.sql("SELECT id,version,name,orcid FROM scholar WHERE lower(name)=? OR orcid=?")
                .params(byline.normalizedName(), byline.orcid().orElse(null))
                .query(
                        (rs, n) -> {
                            UUID id = rs.getObject("id", UUID.class);
                            var author = author(rs.getString("name"), rs.getString("orcid"));
                            return new Person(
                                    id,
                                    rs.getLong("version"),
                                    author,
                                    affiliations(id),
                                    Set.of(),
                                    Set.of());
                        })
                .list();
    }

    private List<Affiliation> affiliations(UUID scholar) {
        return jdbc.sql(
                        "SELECT institution_id,start_on,end_on FROM affiliation WHERE scholar_id=? ORDER BY id")
                .param(scholar)
                .query(
                        (rs, i) ->
                                new Affiliation(
                                        rs.getObject(1, UUID.class),
                                        Optional.ofNullable(rs.getObject(2, LocalDate.class)),
                                        Optional.ofNullable(rs.getObject(3, LocalDate.class))))
                .list();
    }

    private static Author author(String name, String orcid) {
        return new Author(
                name, Normalization.comparison(name), Optional.ofNullable(orcid), List.of());
    }
}
