import React from 'react';
import { DistrictAtlas } from '../components/map/DistrictAtlas';
import { useNavigate, Link } from 'react-router-dom';
import { SearchBar } from '../components/search/SearchBar';
import { LocationDetails } from '../types';
import { ArrowUpRight, ArrowRight, Map, Scale, BookOpen } from 'lucide-react';

const chapters = [
  {name: 'Explore a locality', icon: Map, path: '/explore', text: 'Find nearby schools, clinics and transit stops. Set the distances that matter to you.'},
  {name: 'Compare two areas', icon: Scale, path: '/compare', text: 'Read the same measures side by side, with source differences and coverage gaps marked.'},
  {name: 'Build a report', icon: BookOpen, path: '/reports/create', text: 'Keep a private PDF with local evidence, questions for a site visit and a public reference.'},
];

export const LandingPage: React.FC = () => {
  const navigate = useNavigate();

  const handleLocationSelected = (location: LocationDetails) => {
    // Navigate directly to explore with state
    navigate('/explore', { state: { location } });
  };

  return (
    <div className="max-w-7xl mx-auto px-5 sm:px-8">
      <section className="grid items-center gap-9 lg:grid-cols-[1.08fr_1fr] lg:gap-16 py-8 md:py-12">
        <div className="min-w-0">
          <p className="eyebrow flex items-center gap-3 text-clay"><span className="w-7 h-px bg-bronze"/>Urban atlas · Telangana</p>
          <h1 className="mt-6 font-display text-5xl leading-[.98] tracking-[-.035em] text-ink">
            Neighbourhood research<br/><em className="text-pine">for your next home</em>
          </h1>
          <p className="mt-6 max-w-md leading-relaxed text-slate-600 sm:text-base">
            Find everyday services, check a commute and review groundwater and air quality before a site visit.
          </p>
          <div className="mt-8 relative z-20">
            <SearchBar onLocationSelected={handleLocationSelected} placeholder="Locality or PIN code" />
          </div>
          <div className="flex flex-wrap items-center gap-6 mt-8 text-sm font-semibold">
            <Link to="/explore" className="action">Explore the map <ArrowRight size={17}/></Link>
            <Link to="/compare" className="inline-flex items-center gap-2 hover:text-pine">Compare areas <ArrowUpRight size={16}/></Link>
          </div>
        </div>
        <DistrictAtlas onSelect={handleLocationSelected} />
      </section>
      <nav aria-label="Research tools" className="grid sm:grid-cols-3 border-y border-rule divide-y sm:divide-y-0 sm:divide-x divide-rule">
        {chapters.map(({name, icon: Icon, path, text}, i) =>
          <Link key={path} to={path} className="chapter group py-7 px-2 sm:px-6">
            <div className="flex items-center justify-between text-pine"><span className="eyebrow">0{i+1}</span><Icon size={21} strokeWidth={1.55}/></div>
            <h2 className="font-display text-3xl mt-4 group-hover:text-pine">{name}</h2>
            <p className="mt-2 text-sm leading-relaxed text-slate-600">{text}</p>
          </Link>)}
      </nav>
      <p className="mt-8 text-sm leading-relaxed text-slate-600 max-w-3xl">
        A blank map can mean incomplete coverage. We show what each source can establish and flag what’s missing.{' '}
        <Link to="/how-it-works" className="font-semibold underline underline-offset-4 text-pine">How LocalLens works</Link>
      </p>
    </div>
  );
};
