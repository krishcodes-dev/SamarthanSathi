import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import ResourceMatchCard from './ResourceMatchCard';
import { match } from '../test/data';

describe('ResourceMatchCard', () => {
    it("shows the provider's name and the derived availability", () => {
        render(<ResourceMatchCard match={match(5)} requestId="r1" />);
        expect(screen.getByText('Lilavati Hospital')).toBeInTheDocument();
        expect(screen.getByText('5 units available')).toBeInTheDocument();
    });

    it('says when a resource is out of stock', () => {
        render(
            <ResourceMatchCard
                match={{ ...match(0), availability: 'out_of_stock' }}
                requestId="r1"
            />,
        );
        expect(screen.getByText('0 units out of stock')).toBeInTheDocument();
    });
});
