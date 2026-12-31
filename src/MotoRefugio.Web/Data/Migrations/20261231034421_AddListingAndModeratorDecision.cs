using System;
using Microsoft.EntityFrameworkCore.Migrations;
using Npgsql.EntityFrameworkCore.PostgreSQL.Metadata;

#nullable disable

namespace MotoRefugio.Web.Data.Migrations
{
    /// <inheritdoc />
    public partial class AddListingAndModeratorDecision : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "listing",
                columns: table => new
                {
                    id = table.Column<long>(type: "bigint", nullable: false)
                        .Annotation("Npgsql:ValueGenerationStrategy", NpgsqlValueGenerationStrategy.IdentityByDefaultColumn),
                    host_id = table.Column<long>(type: "bigint", nullable: false),
                    city_id = table.Column<long>(type: "bigint", nullable: false),
                    offers_sofa = table.Column<bool>(type: "boolean", nullable: false),
                    offers_room = table.Column<bool>(type: "boolean", nullable: false),
                    offers_tent = table.Column<bool>(type: "boolean", nullable: false),
                    max_people = table.Column<short>(type: "smallint", nullable: false),
                    house_rules = table.Column<string>(type: "character varying(1000)", maxLength: 1000, nullable: false),
                    max_nights = table.Column<short>(type: "smallint", nullable: false),
                    bike_space = table.Column<bool>(type: "boolean", nullable: false),
                    status = table.Column<string>(type: "text", nullable: false),
                    rejection_reason = table.Column<string>(type: "text", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_listing", x => x.id);
                    table.CheckConstraint("ck_listing_max_nights", "max_nights BETWEEN 1 AND 7");
                    table.CheckConstraint("ck_listing_max_people", "max_people BETWEEN 1 AND 5");
                    table.CheckConstraint("ck_listing_offers_something", "offers_sofa OR offers_room OR offers_tent");
                    table.CheckConstraint("ck_listing_rejection_reason", "status <> 'rejected' OR (rejection_reason IS NOT NULL AND rejection_reason ~ '[^[:space:]]')");
                    table.CheckConstraint("ck_listing_status", "status IN ('pending', 'approved', 'rejected', 'paused')");
                    table.ForeignKey(
                        name: "fk_listing_account_host_id",
                        column: x => x.host_id,
                        principalTable: "account",
                        principalColumn: "id",
                        onDelete: ReferentialAction.Cascade);
                    table.ForeignKey(
                        name: "fk_listing_city_city_id",
                        column: x => x.city_id,
                        principalTable: "city",
                        principalColumn: "id",
                        onDelete: ReferentialAction.Restrict);
                });

            migrationBuilder.CreateTable(
                name: "moderator_decision",
                columns: table => new
                {
                    id = table.Column<long>(type: "bigint", nullable: false)
                        .Annotation("Npgsql:ValueGenerationStrategy", NpgsqlValueGenerationStrategy.IdentityByDefaultColumn),
                    action = table.Column<string>(type: "text", nullable: false),
                    subject_public_id = table.Column<Guid>(type: "uuid", nullable: true),
                    target_label = table.Column<string>(type: "text", nullable: false),
                    reason = table.Column<string>(type: "text", nullable: true),
                    decided_at = table.Column<DateTimeOffset>(type: "timestamp with time zone", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("pk_moderator_decision", x => x.id);
                    table.CheckConstraint("ck_moderator_decision_action", "action IN ('approve', 'reject', 'remove_listing', 'remove_reference', 'delete_user', 'switch_open', 'switch_close')");
                    table.CheckConstraint("ck_moderator_decision_reason", "action IN ('approve', 'switch_open', 'switch_close') OR (reason IS NOT NULL AND reason ~ '[^[:space:]]')");
                });

            migrationBuilder.CreateIndex(
                name: "ix_listing_city_id",
                table: "listing",
                column: "city_id");

            migrationBuilder.CreateIndex(
                name: "ix_listing_host_id",
                table: "listing",
                column: "host_id",
                unique: true);

            migrationBuilder.CreateIndex(
                name: "ix_moderator_decision_decided_at",
                table: "moderator_decision",
                column: "decided_at");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "listing");

            migrationBuilder.DropTable(
                name: "moderator_decision");
        }
    }
}
