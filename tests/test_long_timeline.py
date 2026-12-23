import unittest
from unittest.mock import Mock
from collections import Counter

import core
from local_timeline import LocalTimeline


def long_story(count, days):
    actions = ['paid the seller', 'received a warranty denial', 'sent a repair request',
               'received a conflicting refund offer', 'disputed a delivery signature']
    return '\n'.join(
        f'On {1 + i % days} May 2025 at {8 + i // days // 60:02d}:{i // days % 60:02d}, '
        f'I {actions[i % len(actions)]} and saved invoice reference R{i:04d}.'
        for i in reversed(range(count)))


class LongTimelineTests(unittest.TestCase):
    def test_actions_and_notes(self):
        record = core.offline_intake(
            'I am a student. I live in Pune. On 5 May 2025 I paid Rs. 400 and the seller refused delivery. '
            'I have the invoice and I want a refund. Can I complain?', '')
        self.assertEqual([e['date'] for e in record['events']], ['2025-05-05'] * 2)
        self.assertEqual(record['context'], ['I am a student.'])
        self.assertEqual(record['asked'], ['Can I complain?'])
        self.assertEqual(record['goal'], 'I want a refund.')
        self.assertEqual(record['evidence'], ['I have the invoice'])
        model = LocalTimeline()
        model.process = Mock()
        model.process.poll.return_value = None
        model._structured_reply = Mock(return_value={'order': [2, 1]})
        self.assertIsNone(model.organise(record, ' '.join(e['description'] for e in record['events'])))
        updated = core.offline_intake('I have another screenshot.', '', record)
        self.assertEqual(updated['events'], record['events'])
        self.assertEqual(len(updated['evidence']), 2)

    def test_heading_and_disputed_statement(self):
        record = core.offline_intake(
            '7 May 2025:\nAt 11 am I called and at 12 pm I filed a complaint. '
            'The seller claimed I received the parcel. I did not receive it. '
            'What if they deny it?', '')
        self.assertEqual(len(record['events']), 4)
        self.assertTrue(all(e['date'] == '2025-05-07' for e in record['events']))
        self.assertIn('claimed I received', record['events'][2]['description'])

    def test_mixed_long_account(self):
        story = long_story(120, 6).replace('\n', '\nI have a receipt. What can I do?\n')
        record = core.offline_intake(story, '')
        self.assertEqual(len(record['events']), 120)
        self.assertEqual(len(record['asked']), 119)

    def test_date_heading_across_batch_boundaries(self):
        story = 'On 3 May 2025 I opened a support ticket.\n' + '\n'.join(
            f'At 10:{minute:02d} I recorded a call.' for minute in reversed(range(55)))
        story += '\nThe next day at 9:00 am the replacement arrived.'
        events = core.intake(story, use_live=False)['events']
        self.assertEqual(events[1]['time'], '10:00')
        self.assertEqual(events[-2]['time'], '10:54')
        self.assertEqual(events[-2]['date'], '2025-05-03')
        self.assertIn('inferred', events[-2]['basis'])
        self.assertEqual(events[-1]['date'], '2025-05-04')

    def test_shuffled_and_single_day_timelines(self):
        for count, days in [(81, 1), (144, 6), (300, 15)]:
            story = long_story(count, days)
            record = core.intake(story, use_live=False)
            actual = [event['description'] for event in record['events']]
            self.assertEqual(Counter(story.splitlines()), Counter(actual))
            self.assertEqual(len(record['evidence']), count)
            self.assertEqual(core.validate_record(record), record)
            clocks = [(e['date'], e['time']) for e in record['events']]
            self.assertEqual(clocks, sorted(clocks))
            self.assertTrue(all(0 < end - start <= 24 for start, end in core.timeline_batches(record['events'])))

    def test_ambiguous_batches_and_invalid_model_output(self):
        story = '\n'.join(f'I received response number {i}.' for i in range(103))
        record = core.intake(story, use_live=False)
        model = LocalTimeline()
        model.process = Mock()
        model.process.poll.return_value = None
        model._structured_reply = Mock(side_effect=[
            {'order': list(range(24, 0, -1))}, {'order': [1, 1]}])
        result = model.organise(record, story)
        self.assertEqual(model._structured_reply.call_count, 2)
        self.assertEqual(result['events'][:24], record['events'][:24][::-1])
        self.assertEqual(result['events'][24:], record['events'][24:])

    def test_duplicate_statements_keep_their_evidence(self):
        story = long_story(100, 5)
        repeated = story.splitlines()[0]
        record = core.intake(story + '\n' + repeated, use_live=False)
        self.assertEqual(len(record['events']), 101)
        self.assertEqual(len(record['evidence']), 100)
        updated = core.intake('On 1 June 2025 the seller sent another reply.',
                              previous_record=record, use_live=False)
        self.assertEqual(len(updated['events']), 102)
        self.assertEqual(updated['events'][-1]['date'], '2025-06-01')
