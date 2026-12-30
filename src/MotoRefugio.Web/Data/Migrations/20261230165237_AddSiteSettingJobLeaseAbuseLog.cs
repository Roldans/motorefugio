using System;
using Microsoft.EntityFrameworkCore.Migrations;
using Npgsql.EntityFrameworkCore.PostgreSQL.Metadata;

#nullable disable

namespace MotoRefugio.Web.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddSiteSettingJobLeaseAbuseLog : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "abuse_log_entry",
                columns: table => new
                {
                    id = table.Column<long>(type: "bigint", nullable: false)
                        .Annotation("Npgsql:ValueGenerationStrategy", NpgsqlValueGenerationStrategy.IdentityByDefaultColumn),
                    kind = table.Column<string>(type: "text", nullable: false),
                    key_hash = table.Column<byte[]>(type: "bytea", nullable: false),
                    created_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_abuse_log_entry", x => x.id);
                    table.CheckConstraint("ck_abuse_log_entry_key_hash_length", "octet_length(key_hash) = 32");
                    table.CheckConstraint("ck_abuse_log_entry_kind", "kind IN ('signin_request', 'report', 'request_sent', 'relay_rejected', 'relay_ended_reply')");
                });

            migrationBuilder.CreateTable(
                name: "job_lease",
                columns: table => new
                {
                    job_name = table.Column<string>(type: "character varying(50)", maxLength: 50, nullable: false),
                    leased_until = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false),
                    last_completed_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_job_lease", x => x.job_name);
                });

            migrationBuilder.CreateTable(
                name: "site_setting",
                columns: table => new
                {
                    id = table.Column<long>(type: "bigint", nullable: false),
                    traveller_registration_open = table.Column<bool>(type: "boolean", nullable: false, defaultValue: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_site_setting", x => x.id);
                    table.CheckConstraint("ck_site_setting_single_row", "id = 1");
                });

            migrationBuilder.InsertData(
                table: "site_setting",
                column: "id",
                value: 1L);

            migrationBuilder.CreateIndex(
                name: "ix_abuse_log_entry_created_at",
                table: "abuse_log_entry",
                column: "created_at");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "abuse_log_entry");

            migrationBuilder.DropTable(
                name: "job_lease");

            migrationBuilder.DropTable(
                name: "site_setting");
        }
    }
}
