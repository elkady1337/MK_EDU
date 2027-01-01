# نتائج الاختبار المحلي 20.0.6.1.0

نجح ١٢٢ اختبارًا على mkedu_appcheck بعد تحديث الإضافات السبع. لا تمثل القائمة تجربة يدوية لكل شاشة. يشمل الاختبار الخادمي للاتصال إنشاء الجلسات الداخلية بحساب مرتفع الصلاحية بعد التحقق من عضوية القناة، ويختبر HTTP دخول البوابة بالحسابات المنفصلة.

[التشغيل والحدود](REVIEW-20-6.md)

## mk_edu · 7

- [TestSchool.test_billing](../mk_edu/tests/test_school.py)
- [TestSchool.test_capacity](../mk_edu/tests/test_school.py)
- [TestSchool.test_company](../mk_edu/tests/test_school.py)
- [TestSchool.test_cycle](../mk_edu/tests/test_school.py)
- [TestSchool.test_guardrails](../mk_edu/tests/test_school.py)
- [TestSchool.test_next_year](../mk_edu/tests/test_school.py)
- [TestSchool.test_roles](../mk_edu/tests/test_school.py)

## mk_edu_navigation · 61

- [TestClassroom.test_approval_options](../mk_edu_navigation/tests/test_classroom.py)
- [TestClassroom.test_approval_rejection](../mk_edu_navigation/tests/test_classroom.py)
- [TestClassroom.test_approval_template](../mk_edu_navigation/tests/test_classroom.py)
- [TestClassroom.test_branch_links](../mk_edu_navigation/tests/test_classroom.py)
- [TestClassroom.test_classroom_cards](../mk_edu_navigation/tests/test_classroom.py)
- [TestClassroom.test_department_views_by_role](../mk_edu_navigation/tests/test_classroom.py)
- [TestClassroom.test_double_template](../mk_edu_navigation/tests/test_classroom.py)
- [TestClassroom.test_future_exam](../mk_edu_navigation/tests/test_classroom.py)
- [TestClassroom.test_google_meet](../mk_edu_navigation/tests/test_classroom.py)
- [TestClassroom.test_intake_source](../mk_edu_navigation/tests/test_classroom.py)
- [TestClassroom.test_marks_link](../mk_edu_navigation/tests/test_classroom.py)
- [TestClassroom.test_minutes](../mk_edu_navigation/tests/test_classroom.py)
- [TestClassroom.test_recurring_transport](../mk_edu_navigation/tests/test_classroom.py)
- [TestClassroom.test_schedule](../mk_edu_navigation/tests/test_classroom.py)
- [TestClassroom.test_school_approval](../mk_edu_navigation/tests/test_classroom.py)
- [TestClassroom.test_status_links](../mk_edu_navigation/tests/test_classroom.py)
- [TestClassroom.test_transport_boundaries](../mk_edu_navigation/tests/test_classroom.py)
- [TestClassroom.test_video](../mk_edu_navigation/tests/test_classroom.py)
- [TestLiveWeb.test_meet_redirect](../mk_edu_navigation/tests/test_classroom.py)
- [TestLiveWeb.test_portal_exam](../mk_edu_navigation/tests/test_classroom.py)
- [TestLiveWeb.test_room](../mk_edu_navigation/tests/test_classroom.py)
- [TestInside.test_deadlines](../mk_edu_navigation/tests/test_depth.py)
- [TestInside.test_family_table](../mk_edu_navigation/tests/test_depth.py)
- [TestInside.test_hundred](../mk_edu_navigation/tests/test_depth.py)
- [TestInside.test_media_overview](../mk_edu_navigation/tests/test_depth.py)
- [TestInside.test_paid_membership](../mk_edu_navigation/tests/test_depth.py)
- [TestInside.test_panel](../mk_edu_navigation/tests/test_depth.py)
- [TestInside.test_personal_formula](../mk_edu_navigation/tests/test_depth.py)
- [TestInside.test_route](../mk_edu_navigation/tests/test_depth.py)
- [TestInside.test_session_time](../mk_edu_navigation/tests/test_depth.py)
- [TestInside.test_skills](../mk_edu_navigation/tests/test_depth.py)
- [TestInside.test_statistics](../mk_edu_navigation/tests/test_depth.py)
- [TestInside.test_teaching_load](../mk_edu_navigation/tests/test_depth.py)
- [TestIntakeTemplate.test_website](../mk_edu_navigation/tests/test_depth.py)
- [TestSchoolLinks.test_admissions](../mk_edu_navigation/tests/test_links.py)
- [TestSchoolLinks.test_all_links](../mk_edu_navigation/tests/test_links.py)
- [TestSchoolLinks.test_dashboard](../mk_edu_navigation/tests/test_links.py)
- [TestSchoolLinks.test_guardian](../mk_edu_navigation/tests/test_links.py)
- [TestSchoolLinks.test_notice_receipt](../mk_edu_navigation/tests/test_links.py)
- [TestSchoolLinks.test_student](../mk_edu_navigation/tests/test_links.py)
- [TestSchoolLinks.test_teacher](../mk_edu_navigation/tests/test_links.py)
- [TestSchoolLinks.test_workflows](../mk_edu_navigation/tests/test_links.py)
- [TestSchoolReceipts.test_acknowledge_both_roles](../mk_edu_navigation/tests/test_links.py)
- [TestOperations.test_digital_resource](../mk_edu_navigation/tests/test_operations.py)
- [TestOperations.test_faculty_services](../mk_edu_navigation/tests/test_operations.py)
- [TestOperations.test_form](../mk_edu_navigation/tests/test_operations.py)
- [TestOperations.test_month](../mk_edu_navigation/tests/test_operations.py)
- [TestOperations.test_month_disabled_and_role](../mk_edu_navigation/tests/test_operations.py)
- [TestOperations.test_notice_term_and_links](../mk_edu_navigation/tests/test_operations.py)
- [TestOperations.test_personal_attempt](../mk_edu_navigation/tests/test_operations.py)
- [TestOperations.test_staff](../mk_edu_navigation/tests/test_operations.py)
- [TestGradeDownload.test_grade_file](../mk_edu_navigation/tests/test_operations.py)
- [TestPeriods.test_homework](../mk_edu_navigation/tests/test_periods.py)
- [TestPeriods.test_intake_and_books](../mk_edu_navigation/tests/test_periods.py)
- [TestPeriods.test_journey](../mk_edu_navigation/tests/test_periods.py)
- [TestPeriods.test_limits](../mk_edu_navigation/tests/test_periods.py)
- [TestPeriods.test_paper](../mk_edu_navigation/tests/test_periods.py)
- [TestPeriods.test_pending_roster](../mk_edu_navigation/tests/test_periods.py)
- [TestPeriods.test_school_services](../mk_edu_navigation/tests/test_periods.py)
- [TestPeriodPortal.test_public_window](../mk_edu_navigation/tests/test_periods.py)
- [TestPeriodPortal.test_teacher_family](../mk_edu_navigation/tests/test_periods.py)

## mk_edu_omr · 6

- [TestOptical.test_batch](../mk_edu_omr/tests/test_optical.py)
- [TestOptical.test_full_sheet](../mk_edu_omr/tests/test_optical.py)
- [TestOptical.test_manual](../mk_edu_omr/tests/test_optical.py)
- [TestOptical.test_qr_scale](../mk_edu_omr/tests/test_optical.py)
- [TestOptical.test_quality_and_access](../mk_edu_omr/tests/test_optical.py)
- [TestOptical.test_school_year](../mk_edu_omr/tests/test_optical.py)

## mk_edu_payroll · 1

- [TestSettlement.test_pay_once](../mk_edu_payroll/tests/test_settlement.py)

## mk_edu_school · 40

- [TestFollowup.test_calendar](../mk_edu_school/tests/test_followup.py)
- [TestFollowup.test_leave](../mk_edu_school/tests/test_followup.py)
- [TestFollowup.test_loans](../mk_edu_school/tests/test_followup.py)
- [TestFollowup.test_notice](../mk_edu_school/tests/test_followup.py)
- [TestFollowup.test_priority](../mk_edu_school/tests/test_followup.py)
- [TestFollowup.test_request_http](../mk_edu_school/tests/test_followup.py)
- [TestFollowup.test_scope](../mk_edu_school/tests/test_followup.py)
- [TestJourney.test_two_years](../mk_edu_school/tests/test_journey.py)
- [TestLifecycle.test_appeal](../mk_edu_school/tests/test_journey.py)
- [TestLifecycle.test_reject](../mk_edu_school/tests/test_journey.py)
- [TestLifecycle.test_weights](../mk_edu_school/tests/test_journey.py)
- [TestSchoolBackOffice.test_learning_and_quiz](../mk_edu_school/tests/test_native.py)
- [TestSchoolBackOffice.test_maintenance](../mk_edu_school/tests/test_native.py)
- [TestSchoolBackOffice.test_school_procurement](../mk_edu_school/tests/test_native.py)
- [TestSchoolBackOffice.test_staff](../mk_edu_school/tests/test_native.py)
- [TestOperations.test_actual_menus](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_application_to_graduation](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_bus_pickup](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_clinic_private](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_decision_controls](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_exit_and_indicators](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_exit_clearance](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_failed_graduation](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_pending_mark](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_promotion](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_quality](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_quiz_import](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_rejection](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_required_exam](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_separate_companies](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_service_menus](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_services](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_timetable_and_leave](../mk_edu_school/tests/test_operations.py)
- [TestOperations.test_two_children](../mk_edu_school/tests/test_operations.py)
- [TestSchoolPortal.test_family_portal](../mk_edu_school/tests/test_operations.py)
- [TestSchoolPortal.test_parent_read_only](../mk_edu_school/tests/test_operations.py)
- [TestSchoolPortal.test_print_reports](../mk_edu_school/tests/test_operations.py)
- [TestSchoolPortal.test_public_inquiry](../mk_edu_school/tests/test_operations.py)
- [TestTeacherPortal.test_roundtrip](../mk_edu_school/tests/test_teacher.py)
- [TestTeacherPortal.test_section_isolation](../mk_edu_school/tests/test_teacher.py)

## mk_edu_ui · 4

- [TestDepartments.test_action_views](../mk_edu_ui/tests/test_views.py)
- [TestDepartments.test_new_records](../mk_edu_ui/tests/test_views.py)
- [TestDepartments.test_role_cards](../mk_edu_ui/tests/test_views.py)
- [TestDepartments.test_week_navigation](../mk_edu_ui/tests/test_views.py)

## mk_edu_win_store · 3

- [TestWindowsStore.test_concurrent_writer](../mk_edu_win_store/tests/test_windows.py)
- [TestWindowsStore.test_expired_and_fresh](../mk_edu_win_store/tests/test_windows.py)
- [TestWindowsStore.test_recovery_conflict](../mk_edu_win_store/tests/test_windows.py)

## اختبار التقويم

نجح كذلك اختبار أودو الأصلي google_calendar.tests.test_sync_odoo2google.TestSyncOdoo2GooglePostInstall.test_videocall_location_generation. الإجمالي ١٢٣ اختبارًا دون فشل أو أخطاء. جرى اختبار التحويل الآمن للمدرس والطالب دون اتباع الرابط الخارجي، وتولت المحاكاة دور الحساب المتزامن واستلام الرابط. لم تتم مصادقة حية أو مكالمة على Google Meet.

## تكرار التشغيل على قاعدة اختبار معزولة

    odoo-bin -c appstage.conf -d mkedu_appcheck --http-port=18672 -u google_calendar,mk_edu,mk_edu_school,mk_edu_ui,mk_edu_omr,mk_edu_payroll,mk_edu_win_store,mk_edu_navigation --test-tags /mk_edu_navigation,/mk_edu_ui,/mk_edu_omr,/mk_edu_school,/mk_edu,/mk_edu_win_store,/mk_edu_payroll,/google_calendar:TestSyncOdoo2GooglePostInstall.test_videocall_location_generation --stop-after-init
