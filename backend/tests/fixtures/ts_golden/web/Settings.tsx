export default class Settings extends React.Component {
  componentDidMount() {
    this.load();
  }
  load() {}
  handle = () => {};
  render() {
    return <button onClick={this.handle}>x</button>;
  }
}
